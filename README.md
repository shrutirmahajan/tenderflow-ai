# TenderFlow — Pump Tender Requirement Extractor

> **Tenders in. Requirements out.**  
> Built in Python for pump sales engineers to turn messy multi-file tender packs (digital/scanned PDFs, Excel BOQs, corrigenda, and drawings) into pump-selection specifications, ranked bid warnings, and ready-to-share **PDF, Excel, CSV, and Database JSON** reports.

---

## How to Use (For Sales Engineers — No Coding Needed)

### On Windows (Easiest)
1. Make sure **Python 3.10+** is installed on your computer.
2. Double-click **`start_tenderflow.bat`**.  
   *(First run installs required libraries automatically and opens your browser to `http://127.0.0.1:8000`.)*

### On Mac / Linux / Command Line
```bash
pip install -r requirements.txt
python run.py
```
Your browser opens to **`http://127.0.0.1:8000`**.

### 3 Steps in the Browser
1. **Sign In (or Click "Skip login · Continue in 1 click")**: Sign in with email/password to save your run history, or jump straight in with one click.
2. **Add Your Tender Files & Click `Read Tender Files →`**: Drag and drop all files of one tender together (`.pdf`, `.xlsx`, `.png`, `.jpg`). Digital text, tables, rotated/tilted scans, and drawings are processed automatically offline.
3. **Check Results & Download**:
   - **Check First (Warnings)**: Critical deadlines, corrigendum updates, BOQ mismatches, and quarantined old drafts.
   - **Pumps Needed (Part A)**: Each pump separately with Working + Standby quantity, SI Flow (`m³/hr`), Head (`m`), Motor (`kW`), Voltage, Starting Method, Speed, Efficiency, NPSHr, Liquid/SG/Temperature, Suction, Materials (`MOC`), Standards, Approved Brands, and Special Requirements. Unstated parameters always say **`NOT STATED IN TENDER`** (never guessed).
   - **Rules & Deadlines (Part B)**: Eligibility, documents to submit, EMD, tender fees, penalties, payment, and contract terms ranked `MUST CHECK (CRITICAL)`, `IMPORTANT (HIGH)`, and `NORMAL (ROUTINE)`.
   - **1-Click Downloads**: **PDF Report (`.pdf`)**, **5-Tab Excel Brief (`.xlsx`)**, **Pump Selection CSV (`.csv`)**, and **Database-Ready JSON (`.json`)**.

---

## Key Engineering Capabilities

1. **Multi-Format Ingestion & Scan Repair (`app/ingestion.py`)**
   - Reads digital PDFs, structured PDF tables (`PyMuPDF` + `pdfplumber` fallback), Excel workbooks (`.xlsx`), scanned PDF pages (including mixed digital-header + raster-image pages), and drawings (`.png`, `.jpg`).
   - **Auto-Orientation & Deskew**: Automatically detects `90°`, `180°`, `270°` rotated scans, straightens tilted pages, and reconstructs multi-column visual rows from local ONNX OCR (`RapidOCR`) with zero external binaries.
   - **Per-Sheet Draft & Reference Quarantine**: Automatically ignores superseded Excel draft sheets (`Rev0_draft` / `superseded, do not use`) and isolates existing/reference-only sheets or files without discarding active BOQ sheets or main NIT documents.

2. **Part A — Pump Selection Requirements (`app/extractor_rules.py`, `app/normalizer.py`)**
   - Extracts each pump type separately across vertical Data Sheets, horizontal BOQs, multi-pump tables, and multi-line text sections.
   - Label-aware SI unit conversion (`LPS`, `LPM`, `LPH`, `USGPM`, `MLD`, `cum/hr` → `m³/hr`; `kg/cm²`, `bar`, `kPa`, `psi`, `MWC`, `ft` → `m` adjusted by specific gravity; `HP`/`BHP`/`MW` → `kW`) while preserving raw tender values.
   - Resolves cross-references (`As per Annexure-B`, `Approved Makes`, etc.) and isolates non-pump items (valves, cranes, panels, blowers, piping) into `other_equipment`.

3. **Part B — Bidding Conditions & Discrepancy Audit (`app/cross_ref.py`)**
   - Reconstructs wrapped PDF paragraphs/clauses before extraction so multi-line EMD, turnover, and document requirements are never truncated mid-sentence.
   - Applies corrigenda (single-line, two-line `For/Read`, and tabular corrigenda) over NIT dates and pump specs, flags un-reissued BOQ mismatches, and checks for undersized motors (`P_shaft > motor_kw`) and unrealistic heads/efficiencies.

4. **Database-Ready Output Schema (`app/schemas.py`, `app/service.py`)**
   - Versioned `TenderExtractionResult` (`schema_version: "1.1.0"`) preserved in SQLite (`data/hydrospec.db`) and `.json` exports with typed nullable SI columns, structured `moc` (`casing`, `impeller`, `shaft`, `seal`, `bearings`), and `numeric_inr` values for cross-tender SQL/analytics.
   - Uploaded tender files are deleted immediately after processing.

5. **Optional AI Mode (`app/extractor_ai.py`)**
   - Runs **100% offline** by default with zero API keys.
   - Optionally accepts a `GEMINI_API_KEY` or OpenAI-compatible credentials in `.env` (see `.env.example`) or in the collapsed UI drawer.

---

## Project Structure

```text
tenderflow-ai/
├── app/
│   ├── main.py             # FastAPI web server, auto-session workspace & export endpoints
│   ├── pipeline.py         # End-to-end extraction orchestrator
│   ├── ingestion.py        # PDF, Excel & image ingestion + auto-rotation + RapidOCR
│   ├── extractor_rules.py  # Offline engineering & commercial requirement extractor
│   ├── extractor_ai.py     # Optional Gemini / OpenAI-compatible extractor
│   ├── cross_ref.py        # Corrigendum precedence & cross-document discrepancy auditor
│   ├── normalizer.py       # Label-aware SI unit & Indian currency converters
│   ├── schemas.py          # Versioned database-ready Pydantic v2 schemas
│   ├── service.py          # View mapper & PDF / XLSX / JSON / CSV exporters
│   ├── auth.py             # Account hashing & session helpers (stdlib scrypt)
│   └── db.py               # SQLite job & session persistence
├── static/
│   ├── index.html          # Animated overview landing page
│   ├── signin.html         # Email/password sign-in + 1-click guest workspace
│   ├── app.html            # Plain-English upload & results workspace
│   ├── site.css            # Original visual design & animations
│   ├── site.js             # Shared navigation, reveal & fetch helpers
│   └── motion.js           # 3D hero choreography & undulating wave canvas
├── tests/
│   ├── test_auth_and_service.py
│   └── test_pipeline_e2e.py
├── run.py
├── start_tenderflow.bat
├── start_hydrospec.bat
├── requirements.txt
└── .env.example
```

---

## Automated Tests

```bash
python -m unittest discover -s tests -v
```
