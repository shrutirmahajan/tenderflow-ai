"""Multi-format ingestion: PDF (text + tables + scanned OCR), Excel (.xlsx), and images.

Includes automatic 90/180/270-degree orientation detection, skew angle deskewing,
visual row reconstruction from OCR bounding boxes, and per-sheet quarantine of
superseded drafts and reference-only existing equipment data.
"""

from __future__ import annotations

import io
import logging
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

import cv2
import numpy as np
import openpyxl
import pymupdf

logger = logging.getLogger(__name__)

_OCR_LOCK = threading.Lock()
_OCR_ENGINE = None
_TLS = threading.local()

_TABLE_HINT_RE = re.compile(
    r"\b(?:capacity|discharge|flow\s*(?:rate)?|total\s+(?:dynamic\s+)?head|motor\s*(?:power|rating)|"
    r"boq|schedule\s+of|pump\s+schedule|data\s*sheet|moc|casing|impeller|turbidity|ph\b|"
    r"usgpm|lps|mld|m[³3]/h|kw|hp|bhp|qty|quantity|bill\s+of\s+quant|sl\.?\s*no|"
    r"parameter|requirement|particulars|corrigendum|clause|existing\s+provision|revised\s+provision)\b",
    re.I,
)
_UPRIGHT_WORD_RE = re.compile(
    r"\b(?:pump|flow|head|kw|hp|lps|tender|m3|bar|data|water|sump|clause|section|bid|nit|table|annex|date|level|msl)\b",
    re.I,
)

QUARANTINE_PATTERNS = re.compile(
    r"\b(?:superseded|do\s+not\s+use|obsolete|rev\s*0\s*draft|draft\s*only)\b", re.I
)
REFERENCE_BANNER_RE = re.compile(
    r"\b(?:for\s+reference\s+only|data\s+of\s+existing\s+pumps?|existing\s+pumps?\s+(?:at\s+site|data|schedule)|"
    r"legacy\s+equipment|existing\s+installation\s+data)\b",
    re.I,
)
_MAIN_DOC_NAME_RE = re.compile(r"\b(?:nit|tender|vol|boq|schedule|corrigend|addend|amend|spec|data\s*sheet)\b", re.I)


def _get_ocr(thread_local: bool = False):
    if thread_local:
        eng = getattr(_TLS, "ocr", None)
        if eng is None:
            try:
                from rapidocr_onnxruntime import RapidOCR
                _TLS.ocr = RapidOCR()
            except Exception as e:  # noqa: BLE001
                logger.warning("RapidOCR worker init failed: %s", e)
                _TLS.ocr = False
            eng = _TLS.ocr
        return eng if eng else None

    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        with _OCR_LOCK:
            if _OCR_ENGINE is None:
                try:
                    from rapidocr_onnxruntime import RapidOCR
                    _OCR_ENGINE = RapidOCR()
                except Exception as e:  # noqa: BLE001
                    logger.warning("RapidOCR unavailable: %s", e)
                    _OCR_ENGINE = False
    return _OCR_ENGINE if _OCR_ENGINE else None


@dataclass
class IngestedDocument:
    filename: str
    ext: str
    role: str = "general"  # corrigendum | boq | water_quality | site_data | existing_reference | drawing | nit_main
    text: str = ""
    tables: list[list[list[str]]] = field(default_factory=list)
    quarantined_sheets: list[str] = field(default_factory=list)
    reference_only_sheets: list[str] = field(default_factory=list)
    is_reference_only: bool = False
    ocr_repaired_pages: list[str] = field(default_factory=list)


def _rotate_image(img: np.ndarray, angle: int) -> np.ndarray:
    if angle == 90:
        return cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
    if angle == 180:
        return cv2.rotate(img, cv2.ROTATE_180)
    if angle == 270:
        return cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return img


def _deskew(img: np.ndarray) -> np.ndarray:
    """Correct minor tilt angles (-15..+15 deg) before OCR using (x, y) ink coordinates."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    inv = cv2.bitwise_not(gray)
    _, thresh = cv2.threshold(inv, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    ys, xs = np.where(thresh > 0)
    if len(xs) < 60:
        return img
    coords = np.column_stack((xs, ys)).astype(np.float32)
    angle = cv2.minAreaRect(coords)[-1]
    if angle > 45:
        angle = angle - 90.0
    elif angle < -45:
        angle = 90.0 + angle
    rot = -angle
    if abs(rot) < 0.8 or abs(rot) > 15.0:
        return img
    h, w = img.shape[:2]
    mat = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), rot, 1.0)
    return cv2.warpAffine(img, mat, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def _downscale_for_ocr(img: np.ndarray, max_dim: int = 2200) -> np.ndarray:
    h, w = img.shape[:2]
    longest = max(h, w)
    if longest <= max_dim:
        return img
    scale = max_dim / float(longest)
    return cv2.resize(img, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)


def _crop_to_ink(img: np.ndarray, pad: int = 24) -> Optional[np.ndarray]:
    """Crop large white margins around ink regions; return None if page is effectively blank."""
    sample = img[::4, ::4]
    gray_s = cv2.cvtColor(sample, cv2.COLOR_BGR2GRAY) if sample.ndim == 3 else sample
    mask = gray_s < 235
    if float(np.mean(mask)) < 0.0012:
        return None
    ys, xs = np.where(mask)
    if len(ys) == 0:
        return img
    h, w = img.shape[:2]
    y0 = max(0, int(ys.min()) * 4 - pad)
    y1 = min(h, int(ys.max()) * 4 + pad + 4)
    x0 = max(0, int(xs.min()) * 4 - pad)
    x1 = min(w, int(xs.max()) * 4 + pad + 4)
    if (y1 - y0) * (x1 - x0) >= h * w * 0.85:
        return img
    return img[y0:y1, x0:x1]


def _reconstruct_ocr_lines(res: list[Any]) -> tuple[str, list[float]]:
    """Group RapidOCR boxes onto visual rows left-to-right so scanned tables stay intact."""
    boxes: list[tuple[float, float, float, float, str]] = []
    confs: list[float] = []
    for item in res:
        if len(item) < 2 or not item[1]:
            continue
        txt = str(item[1]).strip()
        if not txt:
            continue
        if len(item) >= 3:
            try:
                confs.append(float(item[2]))
            except (TypeError, ValueError):
                pass
        pts = item[0]
        if isinstance(pts, (list, tuple)) and len(pts) >= 4:
            xs = [float(p[0]) for p in pts]
            ys = [float(p[1]) for p in pts]
            x0, x1 = min(xs), max(xs)
            yc = (min(ys) + max(ys)) * 0.5
            bh = max(8.0, max(ys) - min(ys))
            boxes.append((yc, x0, x1, bh, txt))
        else:
            boxes.append((float(len(boxes) * 20), 0.0, 100.0, 16.0, txt))

    if not boxes:
        return "", confs

    heights = sorted(b[3] for b in boxes)
    med_h = heights[len(heights) // 2]
    row_tol = max(8.0, med_h * 0.58)

    boxes.sort(key=lambda b: (b[0], b[1]))
    rows: list[list[tuple[float, float, float, float, str]]] = []
    for b in boxes:
        if rows and abs(b[0] - rows[-1][0][0]) <= row_tol:
            rows[-1].append(b)
        else:
            rows.append([b])

    out_lines: list[str] = []
    for row in rows:
        row.sort(key=lambda b: b[1])
        if len(row) == 1:
            out_lines.append(row[0][4])
            continue
        # Join adjacent cells on same line; use " | " when visually separated into columns
        parts = [row[0][4]]
        for prev, cur in zip(row, row[1:]):
            gap = cur[1] - prev[2]
            parts.append((" | " if gap > med_h * 1.4 else " ") + cur[4])
        out_lines.append("".join(parts))
    return "\n".join(out_lines), confs


def _ocr_with_orientation(img: np.ndarray, *, thread_local: bool = False) -> tuple[str, int]:
    """Try 0° first (fast path) and rotate 180/90/270 when needed, deskewing tilted candidates."""
    ocr = _get_ocr(thread_local=thread_local)
    if ocr is None:
        return "", 0

    img = _downscale_for_ocr(img)
    cropped = _crop_to_ink(img)
    if cropped is None:
        return "", 0
    img = cropped

    best_score = -1.0
    best_text = ""
    best_angle = 0

    for angle in (0, 180, 90, 270):
        cand = _deskew(_rotate_image(img, angle))
        res, _ = ocr(cand)
        if not res:
            continue
        text, confs = _reconstruct_ocr_lines(res)
        if not text:
            continue
        lines = text.splitlines()
        alpha_chars = sum(1 for c in text if c.isalnum())
        avg_conf = (sum(confs) / len(confs)) if confs else 0.5
        has_words = bool(_UPRIGHT_WORD_RE.search(text))
        eng_bonus = 1.3 if has_words else 1.0
        score = alpha_chars * avg_conf * eng_bonus
        if score > best_score:
            best_score = score
            best_text = text
            best_angle = angle
        # Fast exit only when 0° reads solid upright words cleanly
        if angle == 0 and (
            (has_words and avg_conf >= 0.80 and alpha_chars >= 24 and len(lines) >= 2)
            or (avg_conf >= 0.88 and alpha_chars >= 65 and len(lines) >= 3)
        ):
            break
        if angle != 0 and has_words and avg_conf >= 0.85 and alpha_chars >= 28 and len(lines) >= 2:
            break

    return best_text, best_angle


def _classify_role(filename: str, text: str) -> tuple[str, bool]:
    fn = filename.lower()
    head_sample = (filename + " " + text[:550]).lower()
    sample = (filename + " " + text[:2500]).lower()

    # Only mark an entire file as reference-only when it is dedicated to existing/reference pumps
    fn_says_existing = ("existing" in fn or "legacy" in fn or "reference" in fn) and not _MAIN_DOC_NAME_RE.search(fn)
    if fn_says_existing or REFERENCE_BANNER_RE.search(head_sample):
        return "existing_reference", True
    if any(k in fn for k in ("corrigend", "addend", "amend")) or "corrigendum" in text[:1200].lower():
        return "corrigendum", False
    if any(k in fn for k in ("rwq", "water_qual", "waterqual", "lab_test", "water_analysis")) or re.search(
        r"river\s+water\s+quality|raw\s+water\s+analysis", sample
    ):
        return "water_quality", False
    if any(k in fn for k in ("boq", "schedule-b", "price_sched", "bill of quant")) or fn.endswith(".xlsx"):
        return "boq", False
    if any(k in fn for k in ("site", "meteo")):
        return "site_data", False
    if fn.endswith((".png", ".jpg", ".jpeg")):
        return "drawing", False
    if any(k in fn for k in ("nit", "vol-i", "tender_doc", "main")) or "notice inviting tender" in sample:
        return "nit_main", False
    return "general", False


_COL_SEP_RE = re.compile(r"(?:\|\s*\S|\S\s{3,}\S)")


def _looks_tabular(txt: str) -> bool:
    """True when multi-column spacing/pipes appear alongside table hints (not Key: Value prose)."""
    if not _TABLE_HINT_RE.search(txt):
        return False
    col_lines = 0
    for ln in txt.splitlines():
        if 8 < len(ln) < 180 and _COL_SEP_RE.search(ln):
            col_lines += 1
            if col_lines >= 3:
                return True
    return False


def _flush_ocr_batch(
    batch: list[tuple[int, np.ndarray, str]],
    page_texts: dict[int, str],
    repaired_pages: list[str],
) -> None:
    if not batch:
        return

    def _run_one(item: tuple[int, np.ndarray, str], use_tls: bool) -> tuple[int, str, int, str]:
        pidx, arr, base_txt = item
        ocr_txt, rot = _ocr_with_orientation(arr, thread_local=use_tls)
        return pidx, ocr_txt, rot, base_txt

    if len(batch) >= 4:
        workers = min(3, max(2, os.cpu_count() or 2))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(lambda it: _run_one(it, True), batch))
    else:
        results = [_run_one(it, False) for it in batch]

    for pidx, ocr_txt, rot, base_txt in results:
        if ocr_txt:
            combined = (base_txt + "\n" + ocr_txt).strip()
            page_texts[pidx] = f"--- Page {pidx + 1} ---\n{combined}"
            if rot:
                repaired_pages.append(f"p.{pidx + 1} rotated {rot}°")
    batch.clear()


def _ingest_pdf(
    path: Path,
    progress_cb: Optional[Callable[[str, int], None]] = None,
    pct_lo: int = 15,
    pct_hi: int = 58,
) -> IngestedDocument:
    doc = IngestedDocument(filename=path.name, ext=".pdf")
    page_texts: dict[int, str] = {}
    fallback_tbl_pages: list[int] = []
    ocr_batch: list[tuple[int, np.ndarray, str]] = []

    with pymupdf.open(path) as pdf:
        total = max(1, len(pdf))
        step_every = 50 if total >= 120 else max(1, total)

        for i, page in enumerate(pdf):
            if progress_cb and (i % step_every == 0 or i + 1 == total):
                pct = pct_lo + int(((i + 1) / total) * max(1, pct_hi - pct_lo))
                progress_cb(f"Scanning {path.name} ({i + 1}/{total} pages)", pct)

            txt = (page.get_text("text") or "").strip()
            n_imgs = len(page.get_images(full=False))
            n_draws = len(page.get_drawings())

            if txt:
                page_texts[i] = f"--- Page {i + 1} ---\n{txt}"

            # Table extraction on digital pages with grid lines or columnar spacing
            if len(txt) >= 40:
                is_tabular = _looks_tabular(txt)
                has_grid = is_tabular or n_draws >= 4
                if has_grid:
                    best_rows = 0
                    try:
                        tf = page.find_tables()
                        for t in getattr(tf, "tables", None) or []:
                            raw_rows = t.extract() or []
                            clean_tbl = [[str(c or "").strip() for c in row] for row in raw_rows if any(c for c in row)]
                            if clean_tbl:
                                doc.tables.append(clean_tbl)
                                best_rows = max(best_rows, len(clean_tbl))
                    except Exception:
                        pass
                    if best_rows < 2 and is_tabular:
                        fallback_tbl_pages.append(i)

            # OCR pages that are scanned (< 40 digital chars) OR carry embedded images with sparse digital headers
            needs_ocr = (
                (len(txt) < 40 and (n_imgs > 0 or n_draws >= 8))
                or (len(txt) < 350 and n_imgs >= 1)
            )
            if needs_ocr:
                pix = page.get_pixmap(dpi=200)
                arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)
                if pix.n == 4:
                    arr = cv2.cvtColor(arr, cv2.COLOR_RGBA2BGR)
                elif pix.n == 3:
                    arr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
                else:
                    arr = arr.copy()
                ocr_batch.append((i, arr, txt))
                if len(ocr_batch) >= 12:
                    _flush_ocr_batch(ocr_batch, page_texts, doc.ocr_repaired_pages)

    _flush_ocr_batch(ocr_batch, page_texts, doc.ocr_repaired_pages)

    if fallback_tbl_pages:
        try:
            import pdfplumber

            with pymupdf.open(path) as src_pdf:
                sub = pymupdf.open()
                for pidx in fallback_tbl_pages[:120]:
                    sub.insert_pdf(src_pdf, from_page=pidx, to_page=pidx)
                sub_bytes = io.BytesIO(sub.tobytes())
                sub.close()

            with pdfplumber.open(sub_bytes) as pdfp:
                for ppage in pdfp.pages:
                    for tbl in ppage.extract_tables() or []:
                        clean_tbl = [[str(c or "").strip() for c in row] for row in tbl if any(c for c in row)]
                        if clean_tbl:
                            doc.tables.append(clean_tbl)
        except Exception as e:  # noqa: BLE001
            logger.debug("pdfplumber selective fallback on %s: %s", path.name, e)

    doc.text = "\n\n".join(page_texts[k] for k in sorted(page_texts))
    doc.role, doc.is_reference_only = _classify_role(path.name, doc.text)
    return doc


def _ingest_xlsx(path: Path) -> IngestedDocument:
    doc = IngestedDocument(filename=path.name, ext=".xlsx")
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    text_parts: list[str] = []

    try:
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            rows_raw: list[list[str]] = []
            for r_idx, row in enumerate(ws.iter_rows(values_only=True)):
                if r_idx > 2500:
                    break
                vals = [str(v).strip() if v is not None else "" for v in row]
                if any(vals):
                    rows_raw.append(vals)

            preview_top = sheet_name + "\n" + "\n".join(" ".join(r) for r in rows_raw[:8])
            if QUARANTINE_PATTERNS.search(preview_top):
                doc.quarantined_sheets.append(f"{path.name} :: {sheet_name}")
                continue

            ref_preview = sheet_name + "\n" + "\n".join(" ".join(r) for r in rows_raw[:4])
            if REFERENCE_BANNER_RE.search(ref_preview) or (
                any(k in sheet_name.lower() for k in ("existing", "legacy", "reference"))
                and not _MAIN_DOC_NAME_RE.search(sheet_name.lower())
            ):
                # Isolate ONLY this sheet — never mark active BOQ sheets in other tabs as reference-only!
                doc.reference_only_sheets.append(f"{path.name} :: {sheet_name}")
                continue

            if rows_raw:
                doc.tables.append(rows_raw)
                text_parts.append(
                    f"--- Sheet {sheet_name} ---\n"
                    + "\n".join(" | ".join(v for v in r if v) for r in rows_raw)
                )
    finally:
        wb.close()

    doc.text = "\n\n".join(text_parts)
    if not text_parts and doc.reference_only_sheets and not doc.quarantined_sheets:
        doc.role = "existing_reference"
        doc.is_reference_only = True
    else:
        role, is_ref = _classify_role(path.name, doc.text)
        doc.role = role
        doc.is_reference_only = is_ref
    return doc


def _ingest_image(path: Path) -> IngestedDocument:
    doc = IngestedDocument(filename=path.name, ext=path.suffix.lower())
    data = np.fromfile(str(path), dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is not None:
        ocr_txt, rot = _ocr_with_orientation(img)
        doc.text = ocr_txt
        if rot:
            doc.ocr_repaired_pages.append(f"rotated {rot}°")
    doc.role, doc.is_reference_only = _classify_role(path.name, doc.text)
    return doc


def ingest_pack(
    paths: list[Path],
    progress: Optional[Callable[[str, int], None]] = None,
) -> list[IngestedDocument]:
    """Ingest all files of a tender pack safely and return structured IngestedDocument records."""
    if not paths:
        return []

    def _ingest_one(idx: int, p: Path) -> IngestedDocument:
        ext = p.suffix.lower()
        lo = 15 + int((idx / len(paths)) * 42)
        hi = 15 + int(((idx + 1) / len(paths)) * 42)
        if ext == ".pdf":
            return _ingest_pdf(p, progress_cb=progress if len(paths) == 1 else None, pct_lo=lo, pct_hi=hi)
        if ext == ".xlsx":
            return _ingest_xlsx(p)
        if ext in (".png", ".jpg", ".jpeg"):
            return _ingest_image(p)
        return IngestedDocument(filename=p.name, ext=ext)

    if len(paths) == 1:
        return [_ingest_one(0, paths[0])]

    docs: list[IngestedDocument] = []
    workers = min(3, len(paths), max(2, os.cpu_count() or 2))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(_ingest_one, idx, p) for idx, p in enumerate(paths)]
        for done_i, fut in enumerate(futs, start=1):
            docs.append(fut.result())
            if progress:
                progress(f"Ingested {done_i}/{len(paths)} pack files", 16 + int((done_i / len(paths)) * 40))
    return docs
