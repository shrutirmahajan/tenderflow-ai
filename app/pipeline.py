"""End-to-end tender extraction pipeline wired into app.service."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable, Optional

from .cross_ref import audit_and_apply_corrigenda
from .extractor_ai import extract_with_ai
from .extractor_rules import (
    extract_conditions,
    extract_other_equipment,
    extract_pumps,
    extract_site_and_water,
    merge_pumps,
    pump_dedup_key,
)
from .ingestion import IngestedDocument, ingest_pack
from .normalizer import parse_flow, parse_head, parse_inr, parse_power_kw
from .schemas import (
    NOT_STATED,
    BidCondition,
    MOCSpec,
    OtherEquipment,
    PartAOutput,
    PartBOutput,
    PumpSpec,
    TenderExtractionResult,
)


def _ai_to_pumps(ai_pumps: list[dict[str, Any]]) -> list[PumpSpec]:
    out: list[PumpSpec] = []
    for p in ai_pumps or []:
        if not isinstance(p, dict) or not p.get("pump_name"):
            continue
        moc_d = p.get("moc") if isinstance(p.get("moc"), dict) else {}
        flow_raw = p.get("flow_rate_raw") or NOT_STATED
        head_raw = p.get("head_raw") or NOT_STATED
        motor_raw = p.get("motor_raw") or NOT_STATED
        sg = p.get("specific_gravity")
        flow_si = p.get("flow_rate_m3hr") or (parse_flow(str(flow_raw))[0] if flow_raw != NOT_STATED else None)
        head_si = parse_head(str(head_raw), sg=sg)[0] if head_raw != NOT_STATED else None
        kw_si = p.get("motor_rating_kw") or (parse_power_kw(str(motor_raw))[0] if motor_raw != NOT_STATED else None)
        qw, qs = p.get("qty_working"), p.get("qty_standby")
        out.append(
            PumpSpec(
                pump_name=str(p["pump_name"]),
                pump_type=str(p.get("pump_type") or NOT_STATED),
                data_sheet_ref=str(p.get("data_sheet_ref") or NOT_STATED),
                tag_nos=p.get("tag_nos") if isinstance(p.get("tag_nos"), list) else [],
                qty_working=qw if isinstance(qw, int) else None,
                qty_standby=qs if isinstance(qs, int) else None,
                qty_total=(qw + qs) if isinstance(qw, int) and isinstance(qs, int) else None,
                flow_rate_m3hr=flow_si,
                head_m=head_si,
                motor_rating_kw=kw_si,
                npsh_required_m=p.get("npsh_required_m") if isinstance(p.get("npsh_required_m"), (int, float)) else None,
                efficiency_pct=p.get("efficiency_pct") if isinstance(p.get("efficiency_pct"), (int, float)) else None,
                speed_rpm=p.get("speed_rpm") if isinstance(p.get("speed_rpm"), (int, float)) else None,
                liquid_temp_c=p.get("liquid_temp_c") if isinstance(p.get("liquid_temp_c"), (int, float)) else None,
                specific_gravity=sg if isinstance(sg, (int, float)) else None,
                flow_rate_raw=str(flow_raw),
                head_raw=str(head_raw),
                motor_raw=str(motor_raw),
                suction_conditions=str(p.get("suction_conditions") or NOT_STATED),
                liquid_handled=str(p.get("liquid_handled") or NOT_STATED),
                moc=MOCSpec(
                    casing=str(moc_d.get("casing") or NOT_STATED),
                    impeller=str(moc_d.get("impeller") or NOT_STATED),
                    shaft=str(moc_d.get("shaft") or NOT_STATED),
                    seal=str(moc_d.get("seal") or NOT_STATED),
                    bearings=str(moc_d.get("bearings") or NOT_STATED),
                ),
                voltage_supply=str(p.get("voltage_supply") or NOT_STATED),
                starting_method=str(p.get("starting_method") or NOT_STATED),
                applicable_standards=p.get("applicable_standards") if isinstance(p.get("applicable_standards"), list) else [],
                approved_makes=p.get("approved_makes") if isinstance(p.get("approved_makes"), list) else [],
                special_requirements=p.get("special_requirements") if isinstance(p.get("special_requirements"), list) else [],
                source_files=["AI Engine"],
            )
        )
    return out


def _infer_tender_title(docs: list[IngestedDocument]) -> str:
    for d in docs:
        if d.role == "nit_main":
            for ln in d.text.splitlines()[:25]:
                s = ln.strip()
                if 15 < len(s) < 130 and not s.startswith("---"):
                    return s
    return docs[0].filename if docs else NOT_STATED


def run_pipeline(
    paths: list[str],
    gemini_key: str = "",
    openai_key: str = "",
    openai_base_url: str = "",
    openai_model: str = "",
    progress: Optional[Callable[[str, int], None]] = None,
) -> dict[str, Any]:
    """Run the multi-file tender extraction pipeline and return a versioned database-ready dict."""
    cb = progress or (lambda _stage, _pct: None)
    path_objs = [Path(p) for p in paths]

    cb("Reading PDFs, Excel sheets and scanning images", 16)
    docs = ingest_pack(path_objs, progress=cb)

    cb("Extracting site and water conditions", 60)
    site = extract_site_and_water(docs)
    other = extract_other_equipment(docs)

    cb("Extracting pump requirements and bid rules", 68)
    pumps = extract_pumps(docs, site)
    conditions = extract_conditions(docs)

    ai_raw = extract_with_ai(
        docs,
        {
            "gemini_key": gemini_key,
            "openai_key": openai_key,
            "openai_base_url": openai_base_url,
            "openai_model": openai_model,
        },
    )
    if ai_raw:
        cb("Refining extraction with AI engine", 74)
        ai_pumps = _ai_to_pumps(ai_raw.get("pumps") or [])
        if ai_pumps:
            by_key = {pump_dedup_key(p.pump_name): p for p in pumps}
            for ap in ai_pumps:
                k = pump_dedup_key(ap.pump_name)
                if k in by_key:
                    merge_pumps(by_key[k], ap)
                else:
                    by_key[k] = ap
            pumps = list(by_key.values())

        seen_conds = {c.text.lower()[:80] for c in conditions}
        for ac in ai_raw.get("conditions") or []:
            if isinstance(ac, dict) and ac.get("text"):
                txt = str(ac["text"]).strip()
                if txt.lower()[:80] in seen_conds:
                    continue
                seen_conds.add(txt.lower()[:80])
                sev = str(ac.get("severity") or "ROUTINE").upper()
                conditions.append(
                    BidCondition(
                        severity=sev if sev in ("CRITICAL", "HIGH", "ROUTINE") else "ROUTINE",
                        category=str(ac.get("category") or "Condition"),
                        text=txt,
                        clause_ref=str(ac.get("clause_ref") or NOT_STATED),
                        source=str(ac.get("source") or "AI Engine"),
                        numeric_inr=parse_inr(txt),
                    )
                )

        seen_other = {o.name.lower() for o in other}
        for ao in ai_raw.get("other_equipment") or []:
            if isinstance(ao, dict) and ao.get("name"):
                oname = str(ao["name"]).strip()
                if oname.lower() not in seen_other:
                    seen_other.add(oname.lower())
                    other.append(OtherEquipment(name=oname, qty=ao.get("qty"), source="AI Engine"))

    # Only attach a water report when the pump explicitly references its annexure.
    for p in pumps:
        ref = re.search(r"annex(?:ure)?[\s_-]*([a-z0-9]+)\b", p.liquid_handled, re.I)
        report = re.search(r"annex(?:ure)?[\s_-]*([a-z0-9]+)(?![a-z0-9])", site.water_quality_ref, re.I)
        if ref and report and ref.group(1).lower() == report.group(1).lower():
            if p.specific_gravity is None:
                p.specific_gravity = site.specific_gravity
            if site.liquid != NOT_STATED:
                p.liquid_handled = f"{site.liquid} ({p.liquid_handled})"
            if site.water_quality_ref not in p.source_files:
                p.source_files.append(site.water_quality_ref)
        if p.head_m is None and p.head_raw != NOT_STATED:
            p.head_m = parse_head(p.head_raw, sg=p.specific_gravity)[0]

    cb("Checking updates, deadlines and mismatches", 84)
    diffs, alerts, bid_due, pre_bid = audit_and_apply_corrigenda(docs, pumps)
    from .schemas import DiscrepancyAlert
    for p in pumps:
        if p.head_m is None and p.head_raw != NOT_STATED:
            alerts.append(DiscrepancyAlert(title=f"Unresolved head for {p.pump_name}", detail=f"Raw value: {p.head_raw}. Verify liquid density before converting pressure to head.", source=", ".join(p.source_files)))

    emd_inr = next((c.numeric_inr for c in conditions if "emd" in c.category.lower() and c.numeric_inr), None)
    tender_fee_inr = next((c.numeric_inr for c in conditions if "tender fee" in c.category.lower() and c.numeric_inr), None)
    est_inr = None
    for d in docs:
        if not d.is_reference_only:
            m_est = re.search(r"(?:estimated\s+cost|put\s+to\s+tender|tender\s+value)[^\n]{0,55}", d.text, re.I)
            if m_est:
                est_inr = parse_inr(m_est.group(0))
                if est_inr:
                    break

    quarantined = [q for d in docs for q in d.quarantined_sheets]
    refs = [d.filename for d in docs if d.is_reference_only]
    ref_sheets = [rs for d in docs for rs in d.reference_only_sheets]

    result = TenderExtractionResult(
        tender_title=_infer_tender_title(docs),
        files_processed=[d.filename for d in docs],
        quarantined_sheets=quarantined,
        reference_only_files=refs,
        reference_only_sheets=ref_sheets,
        part_a=PartAOutput(pumps=pumps, site=site, other_equipment=other),
        part_b=PartBOutput(
            conditions=conditions,
            corrigenda=diffs,
            alerts=alerts,
            estimated_cost_inr=est_inr,
            emd_inr=emd_inr,
            tender_fee_inr=tender_fee_inr,
            bid_due_date=bid_due,
            pre_bid_date=pre_bid,
        ),
    )
    cb("Preparing summary and downloads", 95)
    return result.model_dump(mode="json")
