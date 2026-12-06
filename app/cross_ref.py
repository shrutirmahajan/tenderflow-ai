"""Corrigendum order-of-precedence engine and cross-document discrepancy auditor."""

from __future__ import annotations

import re

from .ingestion import IngestedDocument
from .normalizer import parse_flow, parse_head, parse_inr, parse_power_kw
from .schemas import NOT_STATED, CorrigendumDiff, DiscrepancyAlert, PumpSpec

DATE_RE = re.compile(
    r"\b(\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{4}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})\b",
    re.I,
)

AMEND_PAIR_RE = re.compile(
    r"(?:instead\s+of|earlier|was|original(?:ly)?|existing(?:\s+provision)?)\s*[:\-]?\s*(?P<old>[^\n;]{2,55}?)"
    r"\s*(?:,|;|\s)\s*(?:read\s+as|revised(?:\s+to)?|amended\s+to|extended\s+to|new)\s*[:\-]?\s*(?P<new>[^\n.;]{2,65})",
    re.I,
)

_DUE_DATE_LINE_RE = re.compile(
    r"\b(?:last\s+date|bid\s+due\s+date|due\s+date(?:\s+of|\s+for)?\s*(?:bid|submission|tender)?|"
    r"closing\s+date|submission\s+deadline|date\s+of\s+(?:online\s+)?(?:bid\s+)?submission)\b",
    re.I,
)
_PREBID_LINE_RE = re.compile(r"\bpre[-\s]?bid\s*(?:meeting|conference)?\b", re.I)


def extract_base_dates(docs: list[IngestedDocument]) -> tuple[str, str]:
    """Extract initial bid due date and pre-bid date from NIT/main tender docs before corrigenda."""
    bid_due = NOT_STATED
    pre_bid = NOT_STATED
    ordered = sorted(
        [d for d in docs if not d.is_reference_only and d.role != "corrigendum"],
        key=lambda x: (0 if x.role == "nit_main" else 1),
    )
    for d in ordered:
        for ln in d.text.splitlines():
            if bid_due == NOT_STATED and _DUE_DATE_LINE_RE.search(ln):
                m = DATE_RE.search(ln)
                if m:
                    bid_due = m.group(1)
            if pre_bid == NOT_STATED and _PREBID_LINE_RE.search(ln):
                m = DATE_RE.search(ln)
                if m:
                    pre_bid = m.group(1)
    return bid_due, pre_bid


def _targets_pump(pump: PumpSpec, context: str, total_pumps: int) -> bool:
    """Return True only when a corrigendum clause clearly refers to this pump."""
    ctx_l = context.lower()
    if "all pumps" in ctx_l or total_pumps == 1:
        return True
    if any(t.lower() in ctx_l for t in pump.tag_nos):
        return True
    if pump.data_sheet_ref != NOT_STATED and pump.data_sheet_ref.lower() in ctx_l:
        return True
    name_words = [w for w in re.findall(r"[a-z]{4,}", pump.pump_name.lower()) if w not in ("pump", "pumps", "water", "type", "unit")]
    return bool(name_words) and sum(1 for w in name_words if w in ctx_l) >= min(2, len(name_words))


def _apply_corr_entry(
    field_label: str,
    old_v: str,
    new_v: str,
    context: str,
    source_name: str,
    pumps: list[PumpSpec],
    boq_docs: list[IngestedDocument],
    diffs: list[CorrigendumDiff],
    alerts: list[DiscrepancyAlert],
    bid_due: str,
    pre_bid: str,
) -> tuple[str, str]:
    fl = field_label.lower()
    if "due date" in fl:
        dm = DATE_RE.search(new_v)
        if dm:
            new_v = dm.group(1)
        bid_due = new_v
        alerts.append(
            DiscrepancyAlert(
                severity="CRITICAL",
                title=f"Bid due date revised by {source_name}",
                detail=f"Original date '{old_v}' is superseded by revised date '{new_v}'.",
                source=source_name,
            )
        )
    elif "pre-bid" in fl:
        dm = DATE_RE.search(new_v)
        if dm:
            new_v = dm.group(1)
        pre_bid = new_v
    elif "motor" in fl:
        new_kw, new_raw = parse_power_kw(new_v)
        old_kw, _ = parse_power_kw(old_v)
        if new_kw is not None:
            for p in pumps:
                if _targets_pump(p, context, len(pumps)) or (old_kw is not None and p.motor_rating_kw == old_kw):
                    p.motor_rating_kw = new_kw
                    p.motor_raw = new_raw or new_v
            for bd in boq_docs:
                if old_kw is not None and re.search(rf"\b{int(old_kw)}\s*kw\b", bd.text, re.I) and not re.search(rf"\b{int(new_kw)}\s*kw\b", bd.text, re.I):
                    alerts.append(
                        DiscrepancyAlert(
                            severity="CRITICAL",
                            title="BOQ motor rating conflicts with corrigendum",
                            detail=f"{bd.filename} still lists {int(old_kw)} kW while {source_name} revises rating to {int(new_kw)} kW (BOQ not re-issued).",
                            source=f"{bd.filename} vs {source_name}",
                        )
                    )
    elif "flow" in fl:
        new_q, new_qraw = parse_flow(new_v)
        old_q, _ = parse_flow(old_v)
        if new_q is not None:
            for p in pumps:
                if _targets_pump(p, context, len(pumps)) or (old_q is not None and p.flow_rate_m3hr == old_q):
                    p.flow_rate_m3hr = new_q
                    p.flow_rate_raw = new_qraw or new_v
    elif "head" in fl:
        for p in pumps:
            new_h, new_hraw = parse_head(new_v, sg=p.specific_gravity)
            old_h, _ = parse_head(old_v, sg=p.specific_gravity)
            if new_hraw and (_targets_pump(p, context, len(pumps)) or (old_h is not None and p.head_m == old_h)):
                p.head_m = new_h
                p.head_raw = new_hraw
                if source_name not in p.source_files:
                    p.source_files.append(source_name)

    diffs.append(
        CorrigendumDiff(
            field=field_label,
            original=old_v,
            revised=new_v,
            source=source_name,
            affects_pumps=any(k in fl for k in ("motor", "pump", "flow", "head")),
        )
    )
    return bid_due, pre_bid


def audit_and_apply_corrigenda(
    docs: list[IngestedDocument],
    pumps: list[PumpSpec],
) -> tuple[list[CorrigendumDiff], list[DiscrepancyAlert], str, str]:
    """Apply corrigenda over NIT/Data Sheets/BOQs and emit conflict & quality alerts."""
    diffs: list[CorrigendumDiff] = []
    alerts: list[DiscrepancyAlert] = []
    bid_due, pre_bid = extract_base_dates(docs)

    # 1. Quarantine, reference-only, and OCR transparency alerts
    for d in docs:
        for qs in d.quarantined_sheets:
            alerts.append(
                DiscrepancyAlert(
                    severity="HIGH",
                    title="Superseded draft sheet quarantined",
                    detail=f"Sheet '{qs}' was marked superseded/draft and excluded from extraction.",
                    source=d.filename,
                )
            )
        if d.is_reference_only:
            alerts.append(
                DiscrepancyAlert(
                    severity="ROUTINE",
                    title="Reference-only existing equipment isolated",
                    detail=f"File '{d.filename}' contains existing/reference pumps and was kept separate from new scope.",
                    source=d.filename,
                )
            )
        for rs in d.reference_only_sheets:
            alerts.append(
                DiscrepancyAlert(
                    severity="ROUTINE",
                    title="Reference-only sheet isolated",
                    detail=f"Sheet '{rs}' contains existing/reference equipment and was kept separate from new scope.",
                    source=d.filename,
                )
            )
        for rep in d.ocr_repaired_pages:
            alerts.append(
                DiscrepancyAlert(
                    severity="ROUTINE",
                    title="Scanned orientation repaired before OCR",
                    detail=f"Automatically corrected orientation ({rep}) prior to local OCR extraction.",
                    source=d.filename,
                )
            )

    # 2. Extract corrigendum overrides (single-line, two-line For/Read, and tables)
    corr_docs = sorted([d for d in docs if d.role == "corrigendum"], key=lambda x: x.filename.lower())
    boq_docs = [d for d in docs if d.role == "boq" and not d.is_reference_only]

    for cd in corr_docs:
        # 2a. Tabular corrigenda (e.g., Clause | Existing | Revised)
        for tbl in cd.tables:
            if len(tbl) < 2:
                continue
            hdr = [c.lower() for c in tbl[0]]
            old_col = next((i for i, h in enumerate(hdr) if any(k in h for k in ("existing", "original", "earlier", "for"))), -1)
            new_col = next((i for i, h in enumerate(hdr) if any(k in h for k in ("revised", "amended", "read as", "new"))), -1)
            if old_col >= 0 and new_col >= 0 and old_col != new_col:
                for row in tbl[1:]:
                    if max(old_col, new_col) >= len(row):
                        continue
                    old_v = row[old_col].strip()
                    new_v = row[new_col].strip()
                    if old_v and new_v and old_v != new_v:
                        ctx = " ".join(row)
                        bid_due, pre_bid = _apply_corr_entry(
                            _guess_field(ctx), old_v, new_v, ctx, cd.filename, pumps, boq_docs, diffs, alerts, bid_due, pre_bid
                        )

        # 2b. Line-by-line & two-line pair corrigenda
        lines = cd.text.splitlines()
        i = 0
        while i < len(lines):
            clean = lines[i].strip()
            if not clean:
                i += 1
                continue
            pm = AMEND_PAIR_RE.search(clean)
            if pm:
                old_v = pm.group("old").strip(" .:-")
                new_v = pm.group("new").strip(" .:-")
                bid_due, pre_bid = _apply_corr_entry(
                    _guess_field(clean), old_v, new_v, clean, cd.filename, pumps, boq_docs, diffs, alerts, bid_due, pre_bid
                )
            elif re.match(r"^(?:for|existing|original)\s*[:\-]", clean, re.I) and i + 1 < len(lines):
                nxt = lines[i + 1].strip()
                m_new = re.match(r"^(?:read(?:\s+as)?|revised(?:\s+to)?|amended)\s*[:\-]\s*(.+)", nxt, re.I)
                if m_new:
                    old_v = re.sub(r"^(?:for|existing|original)\s*[:\-]\s*", "", clean, flags=re.I).strip()
                    new_v = m_new.group(1).strip()
                    ctx = clean + " " + nxt
                    bid_due, pre_bid = _apply_corr_entry(
                        _guess_field(ctx), old_v, new_v, ctx, cd.filename, pumps, boq_docs, diffs, alerts, bid_due, pre_bid
                    )
                    i += 2
                    continue
            elif re.search(r"(?:due\s+date|submission\s+date|closing\s+date).*(?:extended|revised)", clean, re.I):
                dates = DATE_RE.findall(clean)
                if dates:
                    new_date = dates[-1]
                    orig = dates[0] if len(dates) > 1 else bid_due
                    bid_due = new_date
                    diffs.append(CorrigendumDiff(field="Bid due date", original=orig, revised=new_date, source=cd.filename))
                    alerts.append(
                        DiscrepancyAlert(
                            severity="CRITICAL",
                            title=f"Bid deadline amended in {cd.filename}",
                            detail=f"Deadline updated to {bid_due}.",
                            source=cd.filename,
                        )
                    )
            i += 1

    # 3. Engineering sanity & missing-value audit per pump
    for p in pumps:
        if p.flow_rate_m3hr is None or p.head_m is None:
            alerts.append(
                DiscrepancyAlert(
                    severity="HIGH",
                    title=f"Incomplete duty parameters for {p.pump_name}",
                    detail="Flow rate or total dynamic head was not stated in the extracted text; marked NOT STATED IN TENDER.",
                    source=", ".join(p.source_files),
                )
            )
        if p.head_m is not None and (p.head_m > 450 or p.head_m <= 0):
            alerts.append(
                DiscrepancyAlert(
                    severity="HIGH",
                    title=f"Unrealistic or extreme head ({p.head_m} m) for {p.pump_name}",
                    detail="Verify pressure unit conversion or multi-stage specification in the source datasheet.",
                    source=", ".join(p.source_files),
                )
            )
        if p.efficiency_pct is not None and (p.efficiency_pct > 96 or p.efficiency_pct < 20):
            alerts.append(
                DiscrepancyAlert(
                    severity="HIGH",
                    title=f"Questionable pump efficiency ({p.efficiency_pct}%) for {p.pump_name}",
                    detail="Verify stated pump efficiency against source datasheet.",
                    source=", ".join(p.source_files),
                )
            )
        # Hydraulic power sanity check: P_hyd = sg * 9.80665 * Q * H / 3600
        if p.flow_rate_m3hr and p.head_m and p.motor_rating_kw and p.specific_gravity and p.efficiency_pct and 0 < p.efficiency_pct <= 100:
            sg = p.specific_gravity
            eff = p.efficiency_pct / 100.0
            est_shaft_kw = (sg * 9.80665 * p.flow_rate_m3hr * p.head_m) / (3600.0 * eff)
            if est_shaft_kw > p.motor_rating_kw * 1.15:
                alerts.append(
                    DiscrepancyAlert(
                        severity="HIGH",
                        title=f"Motor rating may be undersized for {p.pump_name}",
                        detail=f"Duty ({p.flow_rate_m3hr} m³/hr @ {p.head_m} m) needs ~{est_shaft_kw:.1f} kW shaft power, exceeding stated {p.motor_rating_kw} kW motor.",
                        source=", ".join(p.source_files),
                    )
                )
        if p.moc.seal == NOT_STATED:
            alerts.append(
                DiscrepancyAlert(
                    severity="ROUTINE",
                    title=f"Shaft seal unspecified for {p.pump_name}",
                    detail="Shaft seal / mechanical seal arrangement is not stated in the tender; kept null.",
                    source=", ".join(p.source_files),
                )
            )

    order = {"CRITICAL": 0, "HIGH": 1, "ROUTINE": 2}
    alerts.sort(key=lambda a: order[a.severity])
    return diffs, alerts, bid_due, pre_bid


def _guess_field(line: str) -> str:
    l = line.lower()
    if any(k in l for k in ("pre-bid", "pre bid")):
        return "Pre-bid meeting date"
    if any(k in l for k in ("due date", "submission", "closing")):
        return "Bid due date"
    if any(k in l for k in ("motor", "kw", "hp")):
        return "Motor rating"
    if any(k in l for k in ("flow", "capacity", "lps", "m3/hr", "mld")):
        return "Pump flow rate"
    if any(k in l for k in ("head", "pressure", "bar", "kg/cm")):
        return "Pump total head"
    if any(k in l for k in ("emd", "earnest money")):
        return "EMD amount"
    return "Tender clause"
