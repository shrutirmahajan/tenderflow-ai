"""Tiny SQLite layer for users, login sessions and extraction jobs (stdlib only)."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Optional

DATA_DIR = Path(os.environ.get("HYDROSPEC_DATA", Path(__file__).resolve().parent.parent / "data"))
DB_PATH = DATA_DIR / "hydrospec.db"
_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL,
  pw_hash TEXT NOT NULL,
  created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  expires REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  status TEXT NOT NULL,
  stage TEXT DEFAULT '',
  progress INTEGER DEFAULT 0,
  files TEXT NOT NULL,
  mode TEXT DEFAULT '',
  result TEXT,
  error TEXT,
  created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS jobs_user ON jobs(user_id, created DESC);
"""


def connect(path: Optional[Path] = None) -> sqlite3.Connection:
    p = Path(path or DB_PATH)
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(p, check_same_thread=False, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(SCHEMA)
    return conn


_conn: Optional[sqlite3.Connection] = None


def db() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        _conn = connect()
    return _conn


def close() -> None:
    """Close the active database connection, if open."""
    global _conn
    if _conn is not None:
        try:
            _conn.close()
        finally:
            _conn = None


def use_path(path: Path) -> None:
    """Point the module at another database file (used by tests)."""
    global _conn
    close()
    _conn = connect(path)


def execute(sql: str, args: tuple = ()) -> sqlite3.Cursor:
    with _lock:
        cur = db().execute(sql, args)
        db().commit()
        return cur


def one(sql: str, args: tuple = ()) -> Optional[sqlite3.Row]:
    with _lock:
        return db().execute(sql, args).fetchone()


def many(sql: str, args: tuple = ()) -> list[sqlite3.Row]:
    with _lock:
        return db().execute(sql, args).fetchall()


# ---- jobs -----------------------------------------------------------------

def job_create(job_id: str, user_id: int, files: list[str]) -> None:
    execute("INSERT INTO jobs (id,user_id,status,stage,progress,files,created) VALUES (?,?,?,?,?,?,?)",
            (job_id, user_id, "running", "Queued", 2, json.dumps(files), time.time()))


def job_update(job_id: str, **fields: Any) -> None:
    if "result" in fields and not isinstance(fields["result"], (str, type(None))):
        fields["result"] = json.dumps(fields["result"])
    cols = ", ".join(f"{k}=?" for k in fields)
    execute(f"UPDATE jobs SET {cols} WHERE id=?", (*fields.values(), job_id))


def job_get(job_id: str, user_id: int) -> Optional[dict]:
    r = one("SELECT * FROM jobs WHERE id=? AND user_id=?", (job_id, user_id))
    return _job_dict(r) if r else None


def job_list(user_id: int, limit: int = 50) -> list[dict]:
    rows = many("SELECT * FROM jobs WHERE user_id=? ORDER BY created DESC LIMIT ?", (user_id, limit))
    return [_job_dict(r, with_result=False) for r in rows]


def _job_dict(r: sqlite3.Row, with_result: bool = True) -> dict:
    d = {"id": r["id"], "status": r["status"], "stage": r["stage"], "progress": r["progress"],
         "files": json.loads(r["files"]), "mode": r["mode"], "error": r["error"], "created": r["created"]}
    if with_result:
        d["result"] = json.loads(r["result"]) if r["result"] else None
    return d
