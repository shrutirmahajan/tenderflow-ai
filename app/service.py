"""Glue between the web layer and the extraction engine.

Handles engine invocation, UI view mapping, database-ready JSON export,
5-tab Excel workbook export, pump-selection CSV export, and PDF brief export.
"""

from __future__ import annotations

import csv
import html
import importlib
import inspect
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

import pymupdf

NOT_STATED = "NOT STATED IN TENDER"
ENGINE_ENTRYPOINTS = ("run_pipeline", "run_extraction", "process_tender", "process_files", "run", "extract")
SEVERITIES = ("critical", "high", "routine")


# --------------------------------------------------------------------------- engine
def _load_engine() -> Optional[Callable]:
    try:
        mod = importlib.import_module("app.pipeline")
    except Exception:
        return None
    for name in ENGINE_ENTRYPOINTS:
        fn = getattr(mod, name, None)
        if callable(fn):
            return fn
    return None


def run_extraction(paths: list[Path], options: dict, progress: Callable[[str, int], None]) -> tuple[dict, str]:
    """Returns (raw_engine_output, mode) where mode is 'offline', 'ai' or 'demo'."""
    fn = _load_engine()
    if fn is None:
        progress("Demo mode: extraction engine not connected", 40)
        return demo_result([p.name for p in paths]), "demo"

    progress("Reading tender pack", 15)
    kwargs: dict[str, Any] = {}
    params = inspect.signature(fn).parameters
    for k, v in (
        ("api_key", options.get("gemini_key")),
        ("gemini_key", options.get("gemini_key")),
        ("openai_key", options.get("openai_key")),
        ("openai_base_url", options.get("openai_base_url")),
        ("openai_model", options.get("openai_model")),
        ("progress", progress),
        ("progress_cb", progress),
        ("on_progress", progress),
    ):
        if v and k in params:
            kwargs[k] = v
    out = fn([str(p) for p in paths], **kwargs)
    if hasattr(out, "model_dump"):
        out = out.model_dump(mode="json")
    elif not isinstance(out, dict):
        out = json.loads(json.dumps(out, default=lambda o: getattr(o, "__dict__", str(o))))
    progress("Building brief", 92)
    return out, ("ai" if (options.get("gemini_key") or options.get("openai_key")) else "offline")


# --------------------------------------------------------------------------- view mapping
def _first(d: dict, *keys: str, default=None):
    for k in keys:
        if isinstance(d, dict) and d.get(k) not in (None, ""):
            return d[k]
    return default


def _sev(s: Any) -> str:
    s = str(s or "").lower()
    return s if s in SEVERITIES else ("critical" if "crit" in s else "high" if "high" in s else "routine")


def _num(v):
    try:
        return None if v is None or v == "" or str(v).upper().startswith("NOT") else round(float(v), 3)
    except (TypeError, ValueError):
        return None


def _clean(v):
    return None if v is None or str(v).strip().upper().startswith("NOT STATED") else v


def to_view(raw: dict) -> dict:
    """Map engine output -> UI shape. Unstated values stay None (never invented)."""
    if "pumps" in raw and "alerts" in raw and "conditions" in raw and raw.get("_view"):
        return raw
    part_a = _first(raw, "part_a", "partA", default={}) or {}
    part_b = _first(raw, "part_b", "partB", default={}) or {}
    pumps_raw = _first(raw, "pumps", default=None) or _first(part_a, "pumps", default=[]) or []
    conds_raw = _first(raw, "conditions", "bid_conditions", default=None) or _first(part_b, "conditions", "bid_conditions", default=[]) or []
    corr_raw = _first(raw, "corrigenda", "corrigendum_changes", "diffs", default=None) or _first(part_b, "corrigenda", "corrigendum_changes", default=[]) or []
    alerts_raw = _first(raw, "alerts", "discrepancies", "traps", default=None) or _first(part_b, "alerts", "discrepancies", "traps", default=[]) or []

    pumps = []
    for p in pumps_raw:
        if not isinstance(p, dict):
            continue
        moc_raw = p.get("moc")
        if isinstance(moc_raw, dict):
            moc_struct = {
                "casing": _clean(moc_raw.get("casing")),
                "impeller": _clean(moc_raw.get("impeller")),
                "shaft": _clean(moc_raw.get("shaft")),
                "seal": _clean(moc_raw.get("seal")),
                "bearings": _clean(moc_raw.get("bearings")),
            }
            moc_str = " · ".join(
                f"{k.replace('_', ' ')}: {v}" for k, v in moc_struct.items() if k != "seal" and v
            )
            seal_val = _clean(_first(p, "seal", "shaft_seal", default=moc_struct["seal"]))
        else:
            moc_struct = {"casing": None, "impeller": None, "shaft": None, "seal": _clean(p.get("seal")), "bearings": None}
            moc_str = _clean(moc_raw)
            seal_val = _clean(_first(p, "seal", "shaft_seal"))

        tags = _first(p, "tag_nos", "tags", default=[])
        qw = _first(p, "qty_working", "working_qty", "working")
        qs = _first(p, "qty_standby", "standby_qty", "standby")
        qt = _first(p, "qty_total")
        if qt is None and isinstance(qw, int) and isinstance(qs, int):
            qt = qw + qs

        pumps.append({
            "name": _first(p, "pump_name", "name", default="Unnamed pump"),
            "pump_type": _clean(_first(p, "pump_type")),
            "data_sheet_ref": _clean(_first(p, "data_sheet_ref")),
            "tags": tags if isinstance(tags, list) else [t.strip() for t in str(tags).split(",") if t.strip()],
            "qty_working": qw,
            "qty_standby": qs,
            "qty_total": qt,
            "flow_m3hr": _num(_first(p, "flow_rate_m3hr")),
            "flow_raw": _clean(_first(p, "flow_rate_raw", "flow_raw", "flow")),
            "head_m": _num(_first(p, "head_m")),
            "head_raw": _clean(_first(p, "head_raw", "head")),
            "motor_rating_kw": _num(_first(p, "motor_rating_kw")),
            "motor_raw": _clean(_first(p, "motor_raw", "motor_rating")),
            "npsh_required_m": _num(_first(p, "npsh_required_m")),
            "npsh_available_m": _num(_first(p, "npsh_available_m")),
            "efficiency_pct": _num(_first(p, "efficiency_pct")),
            "speed_rpm": _num(_first(p, "speed_rpm")),
            "liquid_temp_c": _num(_first(p, "liquid_temp_c")),
            "viscosity_cp": _num(_first(p, "viscosity_cp")),
            "solids_handling": _clean(_first(p, "solids_handling")),
            "flange_size": _clean(_first(p, "flange_size")),
            "moc": moc_str or None,
            "moc_casing": moc_struct["casing"],
            "moc_impeller": moc_struct["impeller"],
            "moc_shaft": moc_struct["shaft"],
            "moc_seal": seal_val,
            "moc_bearings": moc_struct["bearings"],
            "seal": seal_val,
            "liquid_handled": _clean(_first(p, "liquid_handled")),
            "specific_gravity": _num(_first(p, "specific_gravity")),
            "suction_conditions": _clean(_first(p, "suction_conditions")),
            "voltage": _clean(_first(p, "voltage_supply", "voltage")),
            "starting_method": _clean(_first(p, "starting_method")),
            "standards": _first(p, "applicable_standards", default=[]),
            "approved_makes": _first(p, "approved_makes", default=[]),
            "special_requirements": _first(p, "special_requirements", default=[]),
            "source_files": _first(p, "source_files", default=[]),
        })

    conds = [
        {
            "severity": _sev(c.get("severity")),
            "category": c.get("category") or c.get("title") or "Condition",
            "text": c.get("text") or c.get("detail") or c.get("description") or "",
            "source": c.get("source"),
            "clause_ref": _clean(c.get("clause_ref")),
            "numeric_inr": c.get("numeric_inr"),
        }
        for c in conds_raw if isinstance(c, dict)
    ]
    alerts = [
        {
            "severity": _sev(a.get("severity")),
            "title": a.get("title") or a.get("category") or "Alert",
            "detail": a.get("detail") or a.get("text") or a.get("description") or "",
            "source": a.get("source"),
        }
        for a in alerts_raw if isinstance(a, dict)
    ]
    if not alerts:
        alerts = [
            {"severity": c["severity"], "title": c["category"], "detail": c["text"], "source": c["source"]}
            for c in conds if c["severity"] == "critical"
        ]
    corr = [
        {
            "field": c.get("field") or c.get("item") or "",
            "original": c.get("original") or c.get("old") or "",
            "revised": c.get("revised") or c.get("new") or "",
            "source": c.get("source") or c.get("corrigendum"),
            "affects_pumps": bool(c.get("affects_pumps")),
        }
        for c in corr_raw if isinstance(c, dict)
    ]
    site = _first(raw, "site", "site_conditions", default=None) or _first(part_a, "site", "site_conditions", default={}) or {}
    other = _first(raw, "other_equipment", default=None) or _first(part_a, "other_equipment", default=[]) or []
    return {
        "_view": True,
        "schema_version": raw.get("schema_version", "1.1.0"),
        "tender_title": _clean(raw.get("tender_title")),
        "files_processed": raw.get("files_processed", []),
        "bid_due_date": _clean(part_b.get("bid_due_date")) if isinstance(part_b, dict) else None,
        "pre_bid_date": _clean(part_b.get("pre_bid_date")) if isinstance(part_b, dict) else None,
        "quarantined_sheets": raw.get("quarantined_sheets", []),
        "reference_only_files": raw.get("reference_only_files", []),
        "reference_only_sheets": raw.get("reference_only_sheets", []),
        "estimated_cost_inr": part_b.get("estimated_cost_inr") if isinstance(part_b, dict) else None,
        "emd_inr": part_b.get("emd_inr") if isinstance(part_b, dict) else None,
        "tender_fee_inr": part_b.get("tender_fee_inr") if isinstance(part_b, dict) else None,
        "pumps": pumps,
        "alerts": alerts,
        "conditions": conds,
        "corrigenda": corr,
        "site": site if isinstance(site, dict) else {},
        "other_equipment": other,
    }


# --------------------------------------------------------------------------- demo
def demo_result(names: list[str]) -> dict:
    """Sample data returned only when no extraction engine is loaded."""
    return {
        "_view": True,
        "pumps": [
            {
                "name": "Raw Water Transfer Pump",
                "pump_type": "Horizontal Split Case",
                "data_sheet_ref": "DS-17",
                "tags": ["P-101A", "P-101B"],
                "qty_working": 1,
                "qty_standby": 1,
                "qty_total": 2,
                "flow_m3hr": 450.0,
                "flow_raw": "125 LPS",
                "head_m": 42.8,
                "head_raw": "4.2 kg/cm²",
                "motor_rating_kw": 75,
                "motor_raw": "75 kW, 415 V, DOL",
                "moc": "casing: CI · impeller: SS316 · shaft: SS410",
                "moc_casing": "CI",
                "moc_impeller": "SS316",
                "moc_shaft": "SS410",
                "moc_seal": None,
                "moc_bearings": None,
                "seal": None,
            },
            {
                "name": "Treated Water Booster Pump",
                "pump_type": "End Suction Centrifugal",
                "data_sheet_ref": "DS-21",
                "tags": ["P-201A", "P-201B", "P-201C"],
                "qty_working": 2,
                "qty_standby": 1,
                "qty_total": 3,
                "flow_m3hr": 500.0,
                "flow_raw": "12 MLD",
                "head_m": 55.0,
                "head_raw": "55 MWC",
                "motor_rating_kw": None,
                "motor_raw": None,
                "moc": "casing: CI · impeller: bronze",
                "moc_casing": "CI",
                "moc_impeller": "bronze",
                "moc_shaft": None,
                "moc_seal": "Mechanical seal, SiC/SiC",
                "moc_bearings": None,
                "seal": "Mechanical seal, SiC/SiC",
            },
        ],
        "alerts": [
            {"severity": "critical", "title": "Bid due date moved by Corrigendum-02", "detail": "NIT date 14 Jan 2027 is superseded: new due date 28 Jan 2027.", "source": "Corrigendum-02 §1"},
            {"severity": "critical", "title": "BOQ motor rating conflicts with corrigendum", "detail": "BOQ item 12 lists 55 kW; Corrigendum-02 raises P-101 to 75 kW. BOQ was not re-issued.", "source": "BOQ_Rev2.xlsx · row 12"},
            {"severity": "high", "title": "Superseded sheet excluded", "detail": "Sheet 'Rev0_draft' is marked 'superseded, do not use' and was quarantined.", "source": "BOQ_Rev2.xlsx"},
        ],
        "conditions": [
            {"severity": "critical", "category": "Site visit certificate", "text": "Bidders must attach a site-visit certificate signed by the Executive Engineer.", "source": "NIT §4.2"},
            {"severity": "critical", "category": "Land-border restriction", "text": "Bidders from countries sharing a land border with India must be registered with the competent authority.", "source": "NIT §3.7"},
            {"severity": "high", "category": "EMD", "text": "₹ 12,50,000 by online transfer before bid submission.", "source": "NIT §5.1"},
            {"severity": "routine", "category": "Payment", "text": "70% on delivery, 20% on commissioning, 10% after performance test.", "source": "GCC §9"},
        ],
        "corrigenda": [
            {"field": "Bid due date", "original": "14 Jan 2027", "revised": "28 Jan 2027", "source": "Corrigendum-02"},
            {"field": "P-101 motor rating", "original": "55 kW", "revised": "75 kW", "source": "Corrigendum-02"},
        ],
        "site": {"altitude": "420 m above MSL", "ambient_temperature": "45 °C max", "liquid": "Raw river water, SG 1.0", "sump_low_level": NOT_STATED, "water_quality_ref": "WQ-Report-03"},
        "other_equipment": [{"name": "Butterfly valves DN400", "qty": 6}, {"name": "EOT crane 10 t", "qty": 1}],
    }


# --------------------------------------------------------------------------- exports
PUMP_COLS = [
    "name", "pump_type", "data_sheet_ref", "tags",
    "qty_working", "qty_standby", "qty_total",
    "flow_raw", "flow_m3hr", "head_raw", "head_m", "motor_raw", "motor_rating_kw",
    "npsh_required_m", "npsh_available_m", "efficiency_pct", "speed_rpm",
    "liquid_handled", "specific_gravity", "liquid_temp_c", "viscosity_cp",
    "solids_handling", "suction_conditions", "flange_size",
    "voltage", "starting_method",
    "moc_casing", "moc_impeller", "moc_shaft", "moc_seal", "moc_bearings",
    "standards", "approved_makes", "special_requirements", "source_files",
]


def _cell(v):
    return NOT_STATED if v is None or v == "" or v == [] else (", ".join(str(x) for x in v) if isinstance(v, list) else v)


def _fmt_inr(v: Any) -> str:
    if v is None:
        return NOT_STATED
    try:
        n = float(v)
    except (TypeError, ValueError):
        return str(v)
    if n >= 1e7:
        return f"Rs. {n / 1e7:.2f} Crore"
    if n >= 1e5:
        return f"Rs. {n / 1e5:.2f} Lakh"
    return f"Rs. {n:,.0f}"


def _build_pdf_bytes(job: dict, view: dict) -> bytes:
    """Render a clean, plain-English PDF Tender Summary Report using PyMuPDF Story."""
    esc = lambda x: html.escape(str(x if x not in (None, "", []) else NOT_STATED))
    esc_list = lambda arr: html.escape(", ".join(str(x) for x in arr)) if arr else NOT_STATED

    pumps = view.get("pumps") or []
    alerts = view.get("alerts") or []
    conds = view.get("conditions") or []
    corr = view.get("corrigenda") or []
    site = view.get("site") or {}
    other = view.get("other_equipment") or []
    quar = view.get("quarantined_sheets") or []
    ref_files = view.get("reference_only_files") or []
    ref_sheets = view.get("reference_only_sheets") or []

    crit_count = sum(1 for x in alerts + conds if str(x.get("severity", "")).lower() == "critical")

    def sev_badge(sev: str) -> str:
        s = str(sev or "routine").lower()
        if s == "critical":
            return '<span class="badge crit">CRITICAL</span>'
        if s == "high":
            return '<span class="badge high">IMPORTANT</span>'
        return '<span class="badge rout">ROUTINE</span>'

    def pump_cards_html() -> str:
        if not pumps:
            return "<p class='muted'>No pump requirements were found in these files.</p>"
        blocks: list[str] = []
        for idx, p in enumerate(pumps, 1):
            qw = p.get("qty_working")
            qs = p.get("qty_standby")
            qt = p.get("qty_total")
            qty_txt = (
                f"{qw} Working + {qs} Standby (Total: {qt})"
                if qw is not None and qs is not None
                else (f"Total: {qt}" if qt is not None else NOT_STATED)
            )
            flow_txt = f"{p['flow_m3hr']} m³/hr (in tender: {p['flow_raw'] or '-'})" if p.get("flow_m3hr") is not None else NOT_STATED
            head_txt = f"{p['head_m']} m (in tender: {p['head_raw'] or '-'})" if p.get("head_m") is not None else NOT_STATED
            mot_txt = f"{p['motor_rating_kw']} kW (in tender: {p['motor_raw'] or '-'})" if p.get("motor_rating_kw") is not None else NOT_STATED
            npsh_txt = f"{p['npsh_required_m']} m" if p.get("npsh_required_m") is not None else NOT_STATED
            eff_txt = f"{p['efficiency_pct']}%" if p.get("efficiency_pct") is not None else NOT_STATED
            rpm_txt = f"{int(p['speed_rpm'])} rpm" if p.get("speed_rpm") is not None else NOT_STATED
            temp_txt = f"{p['liquid_temp_c']} °C" if p.get("liquid_temp_c") is not None else NOT_STATED
            sg_txt = str(p["specific_gravity"]) if p.get("specific_gravity") is not None else NOT_STATED

            blocks.append(f"""
            <div class="card">
              <h3>{idx}. {esc(p.get('name'))}
                <span class="sub">Type: {esc(p.get('pump_type'))} &nbsp;|&nbsp; Data Sheet: {esc(p.get('data_sheet_ref'))} &nbsp;|&nbsp; Tags: {esc_list(p.get('tags'))}</span>
              </h3>
              <table class="kv">
                <tr><th>Quantity Needed</th><td><b>{esc(qty_txt)}</b></td><th>Source File(s)</th><td>{esc_list(p.get('source_files'))}</td></tr>
                <tr><th>Flow Rate (SI)</th><td><b>{esc(flow_txt)}</b></td><th>Total Head (SI)</th><td><b>{esc(head_txt)}</b></td></tr>
                <tr><th>Motor Rating</th><td><b>{esc(mot_txt)}</b></td><th>Voltage / Starter</th><td>{esc(p.get('voltage'))} / {esc(p.get('starting_method'))}</td></tr>
                <tr><th>Speed / Efficiency</th><td>{esc(rpm_txt)} / {esc(eff_txt)}</td><th>NPSH Required</th><td>{esc(npsh_txt)}</td></tr>
                <tr><th>Liquid / SG / Temp</th><td>{esc(p.get('liquid_handled'))} | SG: {esc(sg_txt)} | {esc(temp_txt)}</td><th>Suction Conditions</th><td>{esc(p.get('suction_conditions'))}</td></tr>
                <tr><th>Casing / Impeller</th><td>Casing: {esc(p.get('moc_casing'))}<br>Impeller: {esc(p.get('moc_impeller'))}</td>
                    <th>Shaft / Seal / Bearings</th><td>Shaft: {esc(p.get('moc_shaft'))}<br>Seal: {esc(p.get('moc_seal'))}<br>Bearings: {esc(p.get('moc_bearings'))}</td></tr>
                <tr><th>Standards</th><td>{esc_list(p.get('standards'))}</td><th>Approved Brands</th><td>{esc_list(p.get('approved_makes'))}</td></tr>
                <tr><th>Special Notes</th><td colspan="3">{esc_list(p.get('special_requirements'))}</td></tr>
              </table>
            </div>
            """)
        return "\n".join(blocks)

    alerts_html = (
        "<table><tr><th style='width:14%'>Priority</th><th style='width:28%'>Issue / Alert</th><th>Details</th><th style='width:18%'>Source</th></tr>"
        + "".join(
            f"<tr><td>{sev_badge(a.get('severity'))}</td><td><b>{esc(a.get('title'))}</b></td><td>{esc(a.get('detail'))}</td><td>{esc(a.get('source'))}</td></tr>"
            for a in alerts
        )
        + "</table>"
        if alerts
        else "<p class='muted'>No conflicts or warnings found.</p>"
    )

    corr_html = (
        "<h2>Changes Made by Corrigendum</h2><table><tr><th>Field</th><th>Original</th><th>Revised (Use This)</th><th>Source</th></tr>"
        + "".join(
            f"<tr><td><b>{esc(c.get('field'))}</b></td><td>{esc(c.get('original'))}</td><td><b>{esc(c.get('revised'))}</b></td><td>{esc(c.get('source'))}</td></tr>"
            for c in corr
        )
        + "</table>"
        if corr
        else ""
    )

    conds_html = (
        "<table><tr><th style='width:14%'>Priority</th><th style='width:20%'>Topic</th><th>Rule / Condition</th><th style='width:18%'>Source</th></tr>"
        + "".join(
            f"<tr><td>{sev_badge(c.get('severity'))}</td><td><b>{esc(c.get('category'))}</b></td><td>{esc(c.get('text'))}</td><td>{esc(c.get('source'))} ({esc(c.get('clause_ref'))})</td></tr>"
            for c in conds
        )
        + "</table>"
        if conds
        else "<p class='muted'>No bidding rules extracted.</p>"
    )

    site_rows = "".join(f"<tr><th style='width:28%'>{esc(k.replace('_', ' ').title())}</th><td>{esc(v)}</td></tr>" for k, v in site.items())
    other_rows = "".join(
        f"<tr><td>{esc(o.get('name') if isinstance(o, dict) else o)}</td><td>{esc(o.get('qty') if isinstance(o, dict) and o.get('qty') is not None else NOT_STATED)}</td><td>{esc(o.get('source') if isinstance(o, dict) else '')}</td></tr>"
        for o in other
    )
    quar_items = "".join(f"<li>Superseded Draft Ignored: {esc(q)}</li>" for q in quar) + "".join(
        f"<li>Existing Equipment Isolated: {esc(r)}</li>" for r in ref_files + ref_sheets
    )

    html_doc = f"""<!doctype html><html><head><meta charset="utf-8"></head><body>
    <div class="header">
      <div class="brand">TENDERFLOW · PUMP TENDER SUMMARY REPORT</div>
      <h1>{esc(view.get('tender_title') or 'Tender Requirement Brief')}</h1>
      <div class="meta">
        Files processed: {len(job.get('files', []))} &nbsp;|&nbsp;
        Generated: {datetime.now(timezone.utc).strftime('%d %b %Y %H:%M UTC')} &nbsp;|&nbsp;
        Note: Unstated items are marked "NOT STATED IN TENDER" (never guessed).
      </div>
    </div>

    <table class="summary">
      <tr>
        <td><small>Pumps Needed</small><br><b>{len(pumps)}</b></td>
        <td><small>Critical Warnings</small><br><b style="color:#b91c1c">{crit_count}</b></td>
        <td><small>Last Bid Date</small><br><b>{esc(view.get('bid_due_date'))}</b></td>
        <td><small>Deposit (EMD)</small><br><b>{esc(_fmt_inr(view.get('emd_inr')))}</b></td>
        <td><small>Tender Fee</small><br><b>{esc(_fmt_inr(view.get('tender_fee_inr')))}</b></td>
      </tr>
    </table>

    <h2>1. Warnings &amp; Discrepancies (Check First)</h2>
    {alerts_html}
    {corr_html}

    <h2>2. Pump Requirements — Part A (Selection Ready, SI Units)</h2>
    {pump_cards_html()}

    <h2>3. Bidding Rules, Eligibility &amp; Contract Terms — Part B</h2>
    {conds_html}

    <h2>4. Site, Water Quality &amp; Other Equipment (Not Pumps)</h2>
    <table>{site_rows}</table>
    {"<h3>Non-Pump Equipment (Separated from Pumps)</h3><table><tr><th>Item</th><th>Qty</th><th>Source</th></tr>" + other_rows + "</table>" if other else ""}
    {"<h3>Ignored Drafts &amp; Reference-Only Files</h3><ul>" + quar_items + "</ul>" if quar_items else ""}
    </body></html>"""

    css = """
    body { font-family: sans-serif; font-size: 8.8pt; color: #111827; line-height: 1.38; }
    .header { border-bottom: 2px solid #4f46e5; padding-bottom: 8px; margin-bottom: 10px; }
    .brand { font-size: 7.5pt; font-weight: bold; color: #4f46e5; letter-spacing: 0.08em; }
    h1 { font-size: 14pt; margin: 4px 0; color: #111827; }
    h2 { font-size: 11pt; color: #1e1b4b; border-bottom: 1px solid #d1d5db; padding-bottom: 3px; margin: 14px 0 6px; }
    h3 { font-size: 9.8pt; margin: 6px 0 4px; color: #111827; }
    .sub { font-weight: normal; font-size: 8pt; color: #4b5563; display: block; margin-top: 2px; }
    .meta { font-size: 7.8pt; color: #4b5563; }
    table { width: 100%; border-collapse: collapse; margin-bottom: 8px; }
    th, td { border: 1px solid #d1d5db; padding: 4px 6px; text-align: left; vertical-align: top; }
    th { background: #f3f4f6; font-weight: bold; color: #1f2937; }
    .summary td { background: #f8fafc; text-align: center; padding: 6px; }
    .summary small { color: #6b7280; font-size: 7.2pt; text-transform: uppercase; }
    .summary b { font-size: 10pt; }
    .card { border: 1px solid #cbd5e1; border-radius: 4px; padding: 6px; margin-bottom: 10px; }
    .badge { padding: 1px 5px; font-size: 7.2pt; font-weight: bold; border-radius: 3px; }
    .badge.crit { background: #fee2e2; color: #991b1b; }
    .badge.high { background: #fef3c7; color: #92400e; }
    .badge.rout { background: #e5e7eb; color: #374151; }
    .muted { color: #6b7280; font-style: italic; }
    """

    buf = io.BytesIO()
    story = pymupdf.Story(html=html_doc, user_css=css)
    writer = pymupdf.DocumentWriter(buf)
    mediabox = pymupdf.paper_rect("a4")
    where = mediabox + (32, 32, -32, -32)
    more = True
    while more:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(dev, pymupdf.Matrix(1, 1))
        writer.end_page()
    writer.close()
    return buf.getvalue()


def export(job: dict, fmt: str) -> tuple[bytes, str, str]:
    raw_or_view = job["result"] or {}
    view = to_view(raw_or_view)
    stem = f"tenderflow_{job['id'][:8]}"

    if fmt == "json":
        # Preserve the full versioned database schema when raw engine output is available
        if "part_a" in raw_or_view and "part_b" in raw_or_view:
            doc = {
                "schema_version": raw_or_view.get("schema_version", "1.1.0"),
                "tender_id": job["id"],
                "extracted_at": datetime.now(timezone.utc).isoformat(),
                "files": job.get("files", []),
                "mode": job.get("mode", "offline"),
                **raw_or_view,
            }
        else:
            doc = {
                "schema_version": view.get("schema_version", "1.1.0"),
                "tender_id": job["id"],
                "tender_title": view.get("tender_title"),
                "bid_due_date": view.get("bid_due_date"),
                "pre_bid_date": view.get("pre_bid_date"),
                "files": job.get("files", []),
                "mode": job.get("mode", "offline"),
                "estimated_cost_inr": view.get("estimated_cost_inr"),
                "emd_inr": view.get("emd_inr"),
                "tender_fee_inr": view.get("tender_fee_inr"),
                "quarantined_sheets": view.get("quarantined_sheets", []),
                "reference_only_files": view.get("reference_only_files", []),
                "reference_only_sheets": view.get("reference_only_sheets", []),
                "pumps": view["pumps"],
                "alerts": view["alerts"],
                "conditions": view["conditions"],
                "corrigenda": view["corrigenda"],
                "site": view["site"],
                "other_equipment": view["other_equipment"],
            }
        return json.dumps(doc, indent=2, ensure_ascii=False).encode("utf-8"), "application/json", stem + ".json"

    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(PUMP_COLS)
        for p in view["pumps"]:
            w.writerow([("" if p.get(c) is None else (";".join(str(x) for x in p[c]) if isinstance(p[c], list) else p[c])) for c in PUMP_COLS])
        return buf.getvalue().encode("utf-8-sig"), "text/csv", stem + ".csv"

    if fmt == "pdf":
        return _build_pdf_bytes(job, view), "application/pdf", stem + ".pdf"

    if fmt == "xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill

        wb = Workbook()
        head = PatternFill("solid", fgColor="1E1B4B")

        def sheet(title, header, rows, first=False):
            ws = wb.active if first else wb.create_sheet()
            ws.title = title
            ws.append(header)
            for c in ws[1]:
                c.font = Font(bold=True, color="FFFFFF")
                c.fill = head
            for r in rows:
                ws.append([_cell(x) for x in r])
            for col in ws.columns:
                ws.column_dimensions[col[0].column_letter].width = min(58, max(14, max(len(str(c.value or "")) for c in col) + 2))
            for row in ws.iter_rows(min_row=2):
                for c in row:
                    c.alignment = Alignment(wrap_text=True, vertical="top")
            ws.freeze_panes = "A2"

        sheet(
            "Warnings & Alerts",
            ["Severity", "Title", "Detail", "Source"],
            [[a["severity"].upper(), a["title"], a["detail"], a["source"]] for a in view["alerts"]],
            first=True,
        )
        sheet("Pumps (Part A)", PUMP_COLS, [[p.get(c) for c in PUMP_COLS] for p in view["pumps"]])
        sheet(
            "Rules & Terms (Part B)",
            ["Severity", "Category", "Condition", "Clause", "Source"],
            [[c["severity"].upper(), c["category"], c["text"], c.get("clause_ref"), c["source"]] for c in view["conditions"]],
        )
        sheet(
            "Corrigenda",
            ["Field", "Original", "Revised", "Source"],
            [[c["field"], c["original"], c["revised"], c["source"]] for c in view["corrigenda"]],
        )
        sheet(
            "Site & Other Items",
            ["Item", "Value"],
            [[k.replace("_", " "), v] for k, v in view["site"].items()]
            + [["Other equipment (not pump)", f"{o.get('name', o)} (Qty: {o.get('qty', 'Not stated')})" if isinstance(o, dict) else o] for o in view["other_equipment"]]
            + [["Ignored draft sheet", q] for q in view.get("quarantined_sheets", [])]
            + [["Reference-only file/sheet", r] for r in (view.get("reference_only_files", []) + view.get("reference_only_sheets", []))],
        )
        bio = io.BytesIO()
        wb.save(bio)
        return bio.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", stem + ".xlsx"

    raise ValueError("Unknown format")
