"""TenderFlow web server: account sessions, background extraction, and PDF/XLSX/JSON/CSV exports."""

from __future__ import annotations

import re
import shutil
import threading
import uuid
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import auth, db, service

load_dotenv()
ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
UPLOADS = ROOT / "uploads"
ALLOWED = {".pdf", ".xlsx", ".png", ".jpg", ".jpeg"}
MAX_FILES, MAX_MB = 40, 300

app = FastAPI(title="TenderFlow", docs_url=None, redoc_url=None)


@app.exception_handler(auth.AuthError)
async def _auth_err(_: Request, e: auth.AuthError):
    return JSONResponse({"detail": e.message}, status_code=e.status)


# ------------------------------------------------------------------ auth
class Creds(BaseModel):
    email: str
    password: str
    name: str = ""


def current_user(request: Request) -> dict:
    u = auth.user_for_token(request.cookies.get(auth.COOKIE))
    if not u:
        raise HTTPException(401, "Please sign in.")
    return u


def _set_cookie(resp: Response, token: str, request: Request) -> None:
    resp.set_cookie(
        auth.COOKIE,
        token,
        max_age=auth.SESSION_DAYS * 86400,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        path="/",
    )


@app.post("/api/auth/register")
def register(c: Creds, request: Request, response: Response):
    user = auth.register(c.email, c.password, c.name)
    _set_cookie(response, auth.create_session(user["id"]), request)
    return {"user": user}


@app.post("/api/auth/login")
def login(c: Creds, request: Request, response: Response):
    user = auth.login(c.email, c.password)
    _set_cookie(response, auth.create_session(user["id"]), request)
    return {"user": user}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response):
    auth.end_session(request.cookies.get(auth.COOKIE))
    response.delete_cookie(
        auth.COOKIE,
        path="/",
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
    )
    return {"ok": True}


@app.get("/api/auth/me")
def me(request: Request):
    return {"user": auth.user_for_token(request.cookies.get(auth.COOKIE))}


# ------------------------------------------------------------------ extraction jobs
def _safe_name(n: str) -> str:
    return re.sub(r"[^A-Za-z0-9._ -]", "_", Path(n).name)[:120] or "file"


def _worker(job_id: str, folder: Path, options: dict) -> None:
    def progress(stage: str, pct: int = 0) -> None:
        db.job_update(job_id, stage=stage, progress=max(1, min(95, int(pct))))

    try:
        paths = sorted(p for p in folder.iterdir() if p.is_file())
        raw, mode = service.run_extraction(paths, options, progress)
        # Store complete database-ready TenderExtractionResult in SQLite
        db.job_update(job_id, status="done", stage="Done", progress=100, mode=mode, result=raw)
    except Exception as e:  # noqa: BLE001 - surfaced to the user
        db.job_update(job_id, status="error", stage="Failed", error=f"{type(e).__name__}: {e}")
    finally:
        shutil.rmtree(folder, ignore_errors=True)  # tender files are deleted immediately after processing


@app.post("/api/extract")
async def extract(
    files: list[UploadFile] = File(...),
    gemini_key: str = Form(""),
    openai_key: str = Form(""),
    openai_base_url: str = Form(""),
    openai_model: str = Form(""),
    user: dict = Depends(current_user),
):
    if not files or len(files) > MAX_FILES:
        raise HTTPException(400, f"Please upload between 1 and {MAX_FILES} files.")
    job_id = uuid.uuid4().hex
    folder = UPLOADS / job_id
    folder.mkdir(parents=True, exist_ok=True)
    names, total = [], 0
    for f in files:
        name = _safe_name(f.filename or "file")
        if Path(name).suffix.lower() not in ALLOWED:
            shutil.rmtree(folder, ignore_errors=True)
            raise HTTPException(400, f"Unsupported file type: {name}. Please upload PDF, Excel (.xlsx), PNG, or JPG files.")
        dest = folder / name
        with dest.open("wb") as out:
            while chunk := await f.read(1 << 20):
                total += len(chunk)
                if total > MAX_MB << 20:
                    shutil.rmtree(folder, ignore_errors=True)
                    raise HTTPException(413, f"Total file size exceeds {MAX_MB} MB.")
                out.write(chunk)
        names.append(name)
    db.job_create(job_id, user["id"], names)
    opts = {
        "gemini_key": gemini_key,
        "openai_key": openai_key,
        "openai_base_url": openai_base_url,
        "openai_model": openai_model,
    }
    threading.Thread(target=_worker, args=(job_id, folder, opts), daemon=True).start()
    return {"job_id": job_id}


@app.get("/api/jobs")
def jobs(user: dict = Depends(current_user)):
    return {"jobs": db.job_list(user["id"])}


@app.get("/api/jobs/{job_id}")
def job(job_id: str, user: dict = Depends(current_user)):
    j = db.job_get(job_id, user["id"])
    if not j:
        raise HTTPException(404, "Job not found.")
    out = dict(j)
    if out.get("result"):
        out["result"] = service.to_view(out["result"])
    return out


@app.get("/api/jobs/{job_id}/download/{fmt}")
def download(job_id: str, fmt: str, user: dict = Depends(current_user)):
    j = db.job_get(job_id, user["id"])
    if not j or j["status"] != "done":
        raise HTTPException(404, "Result not available.")
    if fmt not in ("xlsx", "json", "csv", "pdf"):
        raise HTTPException(404, "Unknown format.")
    body, media, name = service.export(j, fmt)
    return Response(body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ------------------------------------------------------------------ pages
@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")


app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
