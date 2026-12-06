"""Zero-key deterministic engineering & commercial extractor for unseen pump tenders."""

from __future__ import annotations

import re
from typing import Optional

from .ingestion import IngestedDocument
from .normalizer import (
    extract_motor_kw,
    extract_rated_flow,
    extract_rated_head,
    parse_inr,
)
from .schemas import (
    NOT_STATED,
    BidCondition,
    MOCSpec,
    OtherEquipment,
    PumpSpec,
    SiteWaterConditions,
)

OTHER_EQUIP_RE = re.compile(
    r"\b(?:butterfly\s+valve|sluice\s+valve|gate\s+valve|check\s+valve|non[-\s]?return\s+valve|nrv|"
    r"foot\s+valve|air\s+valve|actuator|eot\s+crane|hot\s+crane|chain\s+pulley|gantry\s+crane|"
    r"air\s+blower|compressor|mcc\s+panel|pcc\s+panel|control\s+panel|switchgear|transformer|"
    r"flow\s+meter|electromagnetic\s+flow|pressure\s+gauge|level\s+transmitter|ultrasonic\s+level|"
    r"dosing\s+tank|storage\s+tank|strainer|suction\s+header|delivery\s+manifold|expansion\s+bellow|"
    r"dismantling\s+joint|ms\s+piping|di\s+piping)\b",
    re.I,
)

_NON_PUMP_LEAD = (
    r"the|a|an|this|that|these|those|such|all|any|each|every|said|above|below|existing|new|"
    r"proposed|following|same|similar|other|main|standby|working|spare|common|identical|"
    r"supply|installation|erection|testing|commissioning|providing|provision|item|nos?|"
    r"one|two|three|four|five|six|seven|eight|nine|ten|\d+|"
    r"for|with|and|or|of|to|in|on|by|as|is|are|be|shall|will|can|may|must|should|only|not"
)
_MID_STOP = r"and|or|for|with|of|to|in|on|by|as|is|are|shall|will"

PUMP_LINE_RE = re.compile(
    rf"\b(?!(?:{_NON_PUMP_LEAD})\b)[A-Za-z][A-Za-z0-9/&-]+"
    rf"(?:\s+(?!(?:{_MID_STOP})\b)[A-Za-z0-9/&-]+){{0,4}}\s+pumps?\b",
    re.I,
)

_PROP_KEY_RE = re.compile(
    r"^\s*(?:pump\s*type|type|configuration|construction|duty|application|service|remark|notes?|"
    r"similar\s+to|existing|standby|spare|drive|arrangement|mounting|liquid|fluid|medium)\s*[:=-]",
    re.I,
)
_SECTION_BREAK_RE = re.compile(
    r"^\s*(?:section\s+[ivx0-9]+\s*[-:.]|part\s+[a-z0-9]+\b|commercial\s+terms|eligibility|bid\s+schedule|"
    r"general\s+conditions|special\s+conditions|corrigendum|other\s+equipment|ancillary)\b",
    re.I,
)

_RAW_TAG_RE = re.compile(r"\b([A-Z]{1,4}-\d{2,4}[A-Z]?(?:/[A-Z0-9]{1,3})?)\b")
_STD_TAG_PREFIXES = {
    "IS", "API", "ISO", "IEC", "DIN", "BS", "HI", "ASME", "AWWA", "ASTM", "EN",
    "DS", "TDS", "WTP", "STP", "ETP", "NIT", "GFR", "BOQ", "GCC", "SCC", "ITB",
    "REV", "DOC", "ANNEX", "FIG", "CL", "SEC", "RWQ", "HYD", "DMC",
}

STD_RE = re.compile(
    r"\b(?:IS\s*[-]?\s*\d{3,5}|API\s*[-]?\s*\d{3,4}|ISO\s*[-]?\s*\d{4,5}|IEC\s*[-]?\s*\d{4,5}|"
    r"HI\s*[-]?\s*\d+(?:\.\d+)?|DIN\s*[-]?\s*\d{3,5}|ANSI[/\s]*HI|AWWA\s*[A-Z]\d+|ASME\s*[A-Z0-9.]+)\b",
    re.I,
)
DS_REF_RE = re.compile(
    r"\b(DS-\d{1,4}[A-Z0-9.-]*)\b|\b(?:DS|Data[ \t]*Sheet(?:[ \t]*(?:No\.?|Ref\.?))?|TDS)[ \t]*[:#-][ \t]*([A-Z0-9][A-Z0-9._-]{0,18})",
    re.I,
)

QTY_PAREN_RE = re.compile(
    r"(?P<tot>\d+)\s*(?:nos\.?|units?|sets?)?\s*\(\s*(?P<w>\d+)\s*(?:W|working)\s*[+&/,]\s*(?P<s>\d+)\s*(?:S|stand[-\s]?by)\s*\)",
    re.I,
)
QTY_WS_RE = re.compile(
    r"(?P<w>\d+)\s*(?:W|working)\s*(?:[+&/,]|and)\s*(?P<s>\d+)\s*(?:S|stand[-\s]?by)",
    re.I,
)
QTY_WORK_ONLY_RE = re.compile(r"(?:no\.?\s*of\s+)?working(?:\s+pumps?|\s+units?)?\s*[:=-]\s*(\d+)\b", re.I)
QTY_STDBY_ONLY_RE = re.compile(r"(?:no\.?\s*of\s+)?stand[-\s]?by(?:\s+pumps?|\s+units?)?\s*[:=-]\s*(\d+)\b", re.I)
QTY_SIMPLE_RE = re.compile(r"(?:qty|quantity|no\.?\s*of\s*pumps?)\s*[:=-]?\s*(\d+)\b", re.I)

VOLT_RE = re.compile(r"\b(?:\d{3,4}\s*V(?:olt)?(?:\s*,?\s*\d\s*[- ]?phase)?(?:\s*,?\s*50\s*Hz)?|415\s*V|3\.3\s*kV|6\.6\s*kV|11\s*kV)\b", re.I)
START_RE = re.compile(r"\b(?:DOL|direct\s+on[-\s]?line|star[-\s]?delta|auto[-\s]?transformer|soft\s+starter|VFD|variable\s+frequency\s+drive)\b", re.I)
RPM_RE = re.compile(r"(\d{3,4})\s*rpm\b", re.I)
EFF_RE = re.compile(
    r"(?:(?:pump|guaranteed|min\.?)\s+)?eff(?:iciency)?(?:\s+at\s+duty\s+point|\s+min\.?)?\s*[:=-]?\s*(?:min\.?|>=|>)?\s*(\d{2}(?:\.\d+)?)\s*%",
    re.I,
)
NPSHR_RE = re.compile(
    r"\bNPSH\s*(?:r|reqd|required|\(r\))?\s*[:=-]?\s*(?:max\.?|<=)?\s*(\d+(?:\.\d+)?)\s*m\b",
    re.I,
)
NPSHA_RE = re.compile(
    r"\bNPSH\s*(?:a|avail|available|\(a\))\s*[:=-]?\s*(?:min\.?|>=)?\s*(\d+(?:\.\d+)?)\s*m\b",
    re.I,
)
LIQ_TEMP_RE = re.compile(
    r"(?:liquid|fluid|water|operating|pumping|design)\s+temp(?:erature)?\s*[:=-]?\s*(?:max\.?)?\s*(-?\d+(?:\.\d+)?)\s*°?\s*C\b",
    re.I,
)
VISC_RE = re.compile(r"\bviscosity\s*[:=-]?\s*(\d+(?:\.\d+)?)\s*(?:cp|cst|mpa\.s)\b", re.I)
SOLIDS_RE = re.compile(r"(?:solid(?:s)?\s*(?:size|handling|passage)|max\.?\s*solid|free\s+passage|sphere\s+size)\s*[:=-]\s*([^\n;|]{2,45})", re.I)
FLANGE_RE = re.compile(r"(?:discharge|delivery|suction|nozzle|flange)\s*(?:size|dia(?:meter)?|connection|nb|dn)?\s*[:=-]\s*([^\n;|]{2,45})", re.I)
SG_RE = re.compile(r"\b(?:specific\s+gravity|sp\.?\s*gr\.?|SG)\s*[:=-]?\s*(\d+(?:\.\d+)?)\b", re.I)

SPECIAL_REQ_RE = re.compile(
    r"\b(?:flameproof|explosion\s+proof|ATEX|Ex-d|seismic|witness\s+test|hydraulic\s+test|"
    r"hydrostatic\s+test|cavitation\s+free|dry\s+run\s+protection|variable\s+speed|VFD\s+duty|"
    r"epoxy\s+coat|food\s+grade|potable\s+water\s+coat|NACE|acoustic\s+enclosure)\b",
    re.I,
)

# Technical MOC/spec guard so MOC lines never leak into Part B commercial conditions
_TECH_SPEC_LINE_RE = re.compile(
    r"^\s*(?:casing|impeller|pump\s+shaft|shaft\s+seal|mechanical\s+seal|gland\s+packing|bearings?|"
    r"rated\s+flow|total\s+(?:dynamic\s+)?head|motor\s+rating|npsh|efficiency|speed|suction)\b",
    re.I,
)

# Part B severity & condition classification
CRIT_KW = re.compile(
    r"\b(?:disqualif|reject|liable\s+for\s+rejection|summarily\s+rejected|mandatory|site[\s-]visit|"
    r"emd|earnest\s+money|bid\s+security|land\s+border|gfr\s*144|eligibility|pre[-\s]?qualif|"
    r"annual\s+turnover|net\s+worth|solvency|similar\s+work|past\s+\d+\s+years|"
    r"bid\s+due|submission\s+deadline|last\s+date|closing\s+date|oem\s+authori|"
    r"power\s+of\s+attorney|affidavit|undertaking|cover[-\s]?i|two[-\s]?bid|blacklisting|debarment)\b",
    re.I,
)
HIGH_KW = re.compile(
    r"\b(?:tender\s+fee|cost\s+of\s+tender|document\s+fee|processing\s+fee|"
    r"performance\s+security|security\s+deposit|retention\s+money|additional\s+performance|\baps\b|"
    r"make\s+in\s+india|local\s+content|liquidated\s+damages|penalty|efficiency\s+penalty|"
    r"power\s+penalty|o&m|bid\s+validity|bank\s+guarantee|forfeit|pre[-\s]?bid|"
    r"audited\s+balance\s+sheet|test\s+certificate|type\s+test|gst\s+registration|pan\s+card)\b",
    re.I,
)
ROUTINE_KW = re.compile(
    r"\b(?:payment\s+terms|payment|milestone|warranty|guarantee\s+period|defect\s+liability|\bdlp\b|"
    r"delivery\s+period|delivery\s+schedule|completion\s+period|time\s+of\s+completion|"
    r"commissioning|erection|firm\s+price|price\s+variation|escalation|gst|taxes\s+and\s+duties|"
    r"arbitration|jurisdiction|force\s+majeure|insurance|packing|forwarding|freight|"
    r"third\s+party\s+inspection|\btpi\b|inspection|joint\s+venture|consortium)\b",
    re.I,
)
_COND_QUICK_RE = re.compile(
    f"(?:{CRIT_KW.pattern}|{HIGH_KW.pattern}|{ROUTINE_KW.pattern}|"
    r"\b(?:bidder|tenderer|contractor|supplier)\s+(?:shall|must|is required to)\b)",
    re.I,
)


def _extract_tags(text: str) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for m in _RAW_TAG_RE.finditer(text or ""):
        tok = m.group(1).strip()
        prefix = tok.split("-", 1)[0].upper()
        if prefix in _STD_TAG_PREFIXES:
            continue
        if tok not in seen:
            seen.add(tok)
            out.append(tok)
    return out[:10]


def _infer_pump_type(name: str, block: str) -> str:
    combined = f"{name}\n{block}"
    patterns = [
        (r"\bvertical\s+turbine\b|\bVT\s+pump\b", "Vertical Turbine"),
        (r"\bhorizontal\s+split\s+case\b|\bsplit\s+case\b|\bHSC\b", "Horizontal Split Case"),
        (r"\bend\s+suction\b", "End Suction Centrifugal"),
        (r"\bsubmersible\s+non[-\s]?clog\b|\bnon[-\s]?clog\s+submersible\b", "Submersible Non-Clog"),
        (r"\bsubmersible\b", "Submersible"),
        (r"\baxial\s+flow\b", "Axial Flow"),
        (r"\bmixed\s+flow\b", "Mixed Flow"),
        (r"\b(?:chemical\s+)?dosing\b|\bmetering\b", "Chemical Dosing / Metering"),
        (r"\bmulti[-\s]?stage\b", "Multistage Centrifugal"),
        (r"\bslurry\b", "Slurry / Solids-Handling"),
        (r"\bscrew\b|\bprogressive\s+cavity\b", "Screw / Progressive Cavity"),
        (r"\bcentrifugal\b", "Centrifugal"),
    ]
    for pat, label in patterns:
        if re.search(pat, combined, re.I):
            return label
    return NOT_STATED


def _extract_moc(text: str) -> MOCSpec:
    def find_part(labels: str) -> str:
        m = re.search(rf"(?:{labels})\s*(?:[:=-]|\s{{2,}})\s*([^\n;|,]{{2,45}})", text, re.I)
        if m:
            val = m.group(1).strip(" .:-")
            if val and not val.upper().startswith("NOT STATED"):
                return val
        return NOT_STATED

    casing = find_part(r"casing(?:\s*/\s*bowl)?|volute")
    impeller = find_part(r"impeller")
    shaft = find_part(r"pump\s+shaft|(?<!\w)shaft(?!\s+seal)")
    seal = find_part(r"shaft\s+seal|mechanical\s+seal|gland\s+packing|(?<!\w)seal")
    bearings = find_part(r"bearings?")

    # Fallback for inline composite MOC strings like "MOC: CI casing, SS316 impeller"
    if casing == NOT_STATED:
        m = re.search(r"\b([A-Za-z0-9 /-]{2,22}?)\s+casing\b", text, re.I)
        if m and "moc" in text.lower():
            casing = m.group(1).strip()
    if impeller == NOT_STATED:
        m = re.search(r"\b([A-Za-z0-9 /-]{2,22}?)\s+impeller\b", text, re.I)
        if m and "moc" in text.lower():
            impeller = m.group(1).strip()

    return MOCSpec(casing=casing, impeller=impeller, shaft=shaft, seal=seal, bearings=bearings)


def _extract_qty(text: str) -> tuple[Optional[int], Optional[int], Optional[int]]:
    m = QTY_PAREN_RE.search(text)
    if m:
        w, s = int(m.group("w")), int(m.group("s"))
        return w, s, w + s
    m = QTY_WS_RE.search(text)
    if m:
        w, s = int(m.group("w")), int(m.group("s"))
        return w, s, w + s
    mw = QTY_WORK_ONLY_RE.search(text)
    ms = QTY_STDBY_ONLY_RE.search(text)
    if mw or ms:
        w = int(mw.group(1)) if mw else 0
        s = int(ms.group(1)) if ms else 0
        return w, s, w + s
    m = QTY_SIMPLE_RE.search(text)
    if m:
        tot = int(m.group(1))
        return tot, 0, tot
    return None, None, None


_ALT_RE = re.compile(r"(?:altitude|elevation|msl)\s*[:=-]?\s*(\d+(?:\.\d+)?\s*(?:m|ft)[^\n,;]{0,25})", re.I)
_TMP_RE = re.compile(r"(?:ambient\s+temp(?:erature)?|max\.?\s+temp(?:erature)?)\s*[:=-]?\s*(\d+(?:\.\d+)?\s*°?\s*[CF][^\n,;]{0,15})", re.I)
_LIQ_RE = re.compile(r"(?:liquid\s+handled|fluid(?:\s+handled)?|water\s+type|medium)\s*[:=-]?\s*([^\n;|]{3,55})", re.I)
_PH_RE = re.compile(r"\bpH\s*[:=-]?\s*(\d+(?:\.\d+)?(?:\s*(?:-|to)\s*\d+(?:\.\d+)?)?)", re.I)
_TSS_RE = re.compile(r"(?:turbidity|tss|total\s+suspended\s+solids|suspended\s+solids)\s*[:=-]?\s*([^\n;|,]{2,40})", re.I)
_LWL_RE = re.compile(r"(?:low\s+water\s+level|lowest\s+water\s+level|min\.?\s+water\s+level|\blwl\b|sump\s+low\s+(?:water\s+)?level)\s*[:=-]?\s*([^\n;|,]{2,35})", re.I)
_HWL_RE = re.compile(r"(?:high\s+water\s+level|highest\s+water\s+level|max\.?\s+water\s+level|\bhwl\b|sump\s+high\s+(?:water\s+)?level)\s*[:=-]?\s*([^\n;|,]{2,35})", re.I)
_SITE_HINT_RE = re.compile(
    r"(?:altitude|elevation|msl|ambient\s+temp|liquid\s+handled|fluid|water\s+type|medium|gravity|sp\.?\s*gr|\bsg\b|\bpH\b|turbidity|\btss\b|suspended\s+solids|water\s+level|\blwl\b|\bhwl\b|sump\s+(?:low|high))",
    re.I,
)


def _matching_lines(text: str, pat: re.Pattern[str], max_len: int = 0) -> list[str]:
    out: list[str] = []
    pos = 0
    n = len(text)
    for m in pat.finditer(text):
        if m.start() < pos:
            continue
        ls = text.rfind("\n", pos, m.start()) + 1
        le = text.find("\n", m.end())
        if le == -1:
            le = n
        pos = le + 1
        if not max_len or (le - ls) < max_len:
            out.append(text[ls:le])
    return out


def extract_site_and_water(docs: list[IngestedDocument]) -> SiteWaterConditions:
    """Cross-reference water quality reports, site data files, and main tender specs."""
    site = SiteWaterConditions()
    water_docs = [d for d in docs if d.role in ("water_quality", "site_data")] + [
        d for d in docs if d.role not in ("water_quality", "site_data", "existing_reference")
    ]

    cand_lines: list[str] = []
    for d in water_docs:
        if d.role == "water_quality" and site.water_quality_ref == NOT_STATED:
            site.water_quality_ref = d.filename
        if d.text:
            cand_lines.extend(_matching_lines(d.text, _SITE_HINT_RE, max_len=240))
    joined = "\n".join(cand_lines)

    if site.altitude == NOT_STATED:
        m = _ALT_RE.search(joined)
        if m:
            site.altitude = m.group(1).strip()
    if site.ambient_temperature == NOT_STATED:
        m = _TMP_RE.search(joined)
        if m:
            site.ambient_temperature = m.group(1).strip()
    if site.liquid == NOT_STATED:
        m = _LIQ_RE.search(joined)
        if m:
            site.liquid = m.group(1).strip()
    if site.specific_gravity is None:
        m = SG_RE.search(joined)
        if m:
            try:
                site.specific_gravity = float(m.group(1))
            except ValueError:
                pass
    if site.ph == NOT_STATED:
        m = _PH_RE.search(joined)
        if m:
            site.ph = m.group(1).strip()
    if site.turbidity_tss == NOT_STATED:
        m = _TSS_RE.search(joined)
        if m:
            site.turbidity_tss = m.group(1).strip()
    if site.sump_low_level == NOT_STATED:
        m = _LWL_RE.search(joined)
        if m:
            site.sump_low_level = m.group(1).strip()
    if site.sump_high_level == NOT_STATED:
        m = _HWL_RE.search(joined)
        if m:
            site.sump_high_level = m.group(1).strip()

    return site


_OTHER_HINTS = (
    "valve", "crane", "hoist", "panel", "mcc", "blower", "compressor", "transformer",
    "cable", "flowmeter", "flow meter", "transmitter", "gauge", "actuator", "agitator",
    "screen", "grit", "clarifier", "piping", "header",
)


def extract_other_equipment(docs: list[IngestedDocument]) -> list[OtherEquipment]:
    """Isolate non-pump equipment (valves, cranes, panels, instruments) cleanly."""
    found: dict[str, OtherEquipment] = {}
    for d in docs:
        if d.is_reference_only:
            continue
        for tbl in d.tables:
            for row in tbl:
                line = " ".join(c for c in row if c)
                line_l = line.lower()
                if not line or "pump" in line_l or not any(h in line_l for h in _OTHER_HINTS):
                    continue
                m = OTHER_EQUIP_RE.search(line)
                if m:
                    name = row[0] if row[0] and len(row[0]) > 3 and not re.fullmatch(r"[\d.]+", row[0]) else m.group(0).title()
                    key = name.lower()[:48]
                    if key not in found:
                        qty_m = re.search(r"\b(\d+)\s*(?:nos?\.?|sets?|units?)\b", line, re.I)
                        qty = int(qty_m.group(1)) if qty_m and int(qty_m.group(1)) < 500 else None
                        found[key] = OtherEquipment(name=name[:90], qty=qty, category=m.group(0).title(), source=d.filename)
        for ln in d.text.splitlines():
            if len(ln) > 160:
                continue
            ln_l = ln.lower()
            if "pump" in ln_l or not any(h in ln_l for h in _OTHER_HINTS):
                continue
            m = OTHER_EQUIP_RE.search(ln)
            if m:
                key = m.group(0).lower()
                if key not in found:
                    qty_m = re.search(r"(?:qty|nos?\.?)\s*[:=-]?\s*(\d+)", ln, re.I)
                    found[key] = OtherEquipment(
                        name=m.group(0).title(),
                        qty=int(qty_m.group(1)) if qty_m else None,
                        category=m.group(0).title(),
                        source=d.filename,
                    )
    return list(found.values())


def _parse_pump_block(name: str, block: str, source_file: str, default_sg: Optional[float]) -> PumpSpec:
    sg_m = SG_RE.search(block)
    sg = float(sg_m.group(1)) if sg_m else None
    sg_val = sg

    flow_si, flow_raw = extract_rated_flow(block)
    head_si, head_raw = extract_rated_head(block, sg=sg_val)
    kw_si, kw_raw = extract_motor_kw(block)
    qw, qs, qt = _extract_qty(block)
    ds_m = DS_REF_RE.search(block)
    ds_ref = (ds_m.group(1) or ds_m.group(2)).strip() if ds_m else NOT_STATED
    tags = _extract_tags(block)

    suct_m = re.search(r"(?:suction\s*(?:conditions?|lift|head|type)|submergence)\s*[:=-]\s*([^\n;|]{3,65})", block, re.I)
    liq_m = re.search(r"(?:liquid(?:\s+handled)?|fluid(?:\s+handled)?)\s*[:=-]\s*([^\n;|]{3,55})", block, re.I)
    volt_m = VOLT_RE.search(block)
    start_m = START_RE.search(block)
    rpm_m = RPM_RE.search(block)
    eff_m = EFF_RE.search(block)
    npshr_m = NPSHR_RE.search(block)
    npsha_m = NPSHA_RE.search(block)
    temp_m = LIQ_TEMP_RE.search(block)
    visc_m = VISC_RE.search(block)
    solids_m = SOLIDS_RE.search(block)
    flange_m = FLANGE_RE.search(block)
    makes_m = re.search(r"(?:approved\s+makes?|preferred\s+makes?|approved\s+vendors?)\s*[:=-]\s*([^\n;]{3,110})", block, re.I)

    standards = list(dict.fromkeys(s.upper().replace("  ", " ") for s in STD_RE.findall(block)))
    makes = [x.strip() for x in re.split(r"[,/]", makes_m.group(1)) if x.strip()] if makes_m else []
    specials = list(dict.fromkeys(s.strip() for s in SPECIAL_REQ_RE.findall(block)))

    clean_title = _clean_pump_name(name)
    return PumpSpec(
        pump_name=clean_title,
        pump_type=_infer_pump_type(clean_title, block),
        data_sheet_ref=ds_ref,
        tag_nos=tags,
        qty_working=qw,
        qty_standby=qs,
        qty_total=qt,
        flow_rate_m3hr=flow_si,
        head_m=head_si,
        motor_rating_kw=kw_si,
        npsh_required_m=float(npshr_m.group(1)) if npshr_m else None,
        npsh_available_m=float(npsha_m.group(1)) if npsha_m else None,
        efficiency_pct=float(eff_m.group(1)) if eff_m else None,
        speed_rpm=float(rpm_m.group(1)) if rpm_m else None,
        specific_gravity=sg,
        liquid_temp_c=float(temp_m.group(1)) if temp_m else None,
        viscosity_cp=float(visc_m.group(1)) if visc_m else None,
        flow_rate_raw=flow_raw or NOT_STATED,
        head_raw=head_raw or NOT_STATED,
        motor_raw=kw_raw or NOT_STATED,
        suction_conditions=suct_m.group(1).strip() if suct_m else NOT_STATED,
        liquid_handled=liq_m.group(1).strip() if liq_m else NOT_STATED,
        solids_handling=solids_m.group(1).strip() if solids_m else NOT_STATED,
        flange_size=flange_m.group(1).strip() if flange_m else NOT_STATED,
        moc=_extract_moc(block),
        voltage_supply=volt_m.group(0).strip() if volt_m else NOT_STATED,
        starting_method=start_m.group(0).strip() if start_m else NOT_STATED,
        applicable_standards=standards,
        approved_makes=makes,
        special_requirements=specials,
        source_files=[source_file],
    )


def _clean_pump_name(raw: str) -> str:
    s = re.sub(r"\s+", " ", raw or "").strip(" :-•|")
    s = re.sub(r"\(\s*tags?\s*[:=-][^)]*\)", "", s, flags=re.I)
    s = re.sub(r"^(?:(?:sl\.?\s*no\.?|sr\.?\s*no\.?|item(?:\s+no\.?)?)\s*\d+[:.)\s-]+|\d+(?:\.\d+)*[.)]?\s+)", "", s, flags=re.I)
    s = re.sub(r"^(?:data\s*sheet\s*(?:no\.?|ref\.?)?\s*[:#-]?\s*[A-Z0-9._-]*\s*[:.-]\s*|pump\s*type\s*\d+\s*[:.-]\s*)", "", s, flags=re.I)
    # If line is "<Pump Name>: <prose/details...>", keep the concise pump name before ":"
    if ":" in s:
        left = s.split(":", 1)[0].strip()
        if re.search(r"\bpumps?\b", left, re.I):
            s = left
    s = re.sub(r"\s*,\s*(?:data\s*sheet|ds|tag)\b.*$", "", s, flags=re.I)
    s = s.strip(" :-•|,") or raw.strip()
    return s.title() if s.isupper() and len(s) > 4 else s


def _merge_pumps(existing: PumpSpec, incoming: PumpSpec) -> PumpSpec:
    """Combine complementary details from BOQ + Data Sheet for the same pump type."""
    for fld in (
        "flow_rate_m3hr", "head_m", "motor_rating_kw", "npsh_required_m", "npsh_available_m",
        "efficiency_pct", "speed_rpm", "specific_gravity", "liquid_temp_c", "viscosity_cp",
        "qty_working", "qty_standby", "qty_total",
    ):
        if getattr(existing, fld) is None and getattr(incoming, fld) is not None:
            setattr(existing, fld, getattr(incoming, fld))
    for fld in (
        "pump_type", "data_sheet_ref", "flow_rate_raw", "head_raw", "motor_raw",
        "suction_conditions", "liquid_handled", "solids_handling", "flange_size",
        "voltage_supply", "starting_method",
    ):
        if getattr(existing, fld) == NOT_STATED and getattr(incoming, fld) != NOT_STATED:
            setattr(existing, fld, getattr(incoming, fld))
    for mf in ("casing", "impeller", "shaft", "seal", "bearings"):
        if getattr(existing.moc, mf) == NOT_STATED and getattr(incoming.moc, mf) != NOT_STATED:
            setattr(existing.moc, mf, getattr(incoming.moc, mf))
    for lf in ("tag_nos", "applicable_standards", "approved_makes", "special_requirements", "source_files"):
        merged = list(dict.fromkeys(getattr(existing, lf) + getattr(incoming, lf)))
        setattr(existing, lf, merged)
    return existing


_BOQ_HDR_KW = re.compile(
    r"\b(?:flow|capacity|discharge|head|motor|power|kw|hp|bhp|qty|quantity|nos|w\+s|moc|casing|"
    r"impeller|shaft|seal|liquid|fluid|medium|slurry|speed|rpm|voltage|tag|description|pump|equipment|service|standard|make)\b",
    re.I,
)
_VERT_PARAM_KW = re.compile(
    r"\b(?:capacity|flow|discharge|head|tdh|motor|power|working|standby|qty|quantity|casing|"
    r"impeller|shaft|seal|bearing|npsh|efficiency|speed|rpm|liquid|fluid|voltage|starting|"
    r"tag|standard|make|temperature|suction|gravity)\b",
    re.I,
)
_HDR_UNIT_RE = re.compile(
    r"\b((?:m[³3]|cum)\s*/\s*(?:hr|h|s|min)|kl\s*/\s*hr|klph|cmh|usgpm|igpm|gpm|mld|lps|l/s|lit/sec|lit/s|"
    r"lpm|l/min|lph|l/hr|cumec|kgf?\s*/\s*cm[²2]|mwc|mlc|kpa|mpa|bar|psi|ft|feet|mtrs?|metres?|meters?|"
    r"kw|bhp|hp|mw|rpm)\b|(?:\(|in\s+)(m)\b",
    re.I,
)
_PURE_NUM_RE = re.compile(r"^\d[\d,]*(?:\.\d+)?$")
_PUMP_SIGNAL_RE = re.compile(
    r"(?:\b(?:lps|(?:m[³3]|cum)/h|mld|usgpm|igpm|gpm|lpm|kw|hp|bhp|mwc|bar|kgf?/cm|ft|npsh|rpm|"
    r"working|standby|casing|impeller|suction|qty|quantity|flow|head|capacity|discharge|ds[-:#]?\s*[a-z0-9])\b|\d\s*w\s*\+\s*\d\s*s)",
    re.I,
)


def _repeated_header_lines(lines: list[str]) -> set[str]:
    if len(lines) < 300:
        return set()
    from collections import Counter
    counts = Counter(ln.strip() for ln in lines if 6 < len(ln.strip()) < 110 and ":" not in ln)
    return {s for s, c in counts.items() if c >= 8}


def pump_dedup_key(name: str) -> str:
    """Canonicalize a pump name across NIT/BOQ variants for deduplication."""
    s = _clean_pump_name(name)
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"\b[A-Z]{1,4}-\d{2,4}[A-Z]?(?:/[A-Z0-9]+)*\b", " ", s)
    norm = re.sub(r"[^a-z0-9]", "", s.lower())
    norm = re.sub(r"pumps$", "pump", norm)
    return (norm or re.sub(r"[^a-z0-9]", "", (name or "").lower()))[:32]


def _find_header_row(tbl: list[list[str]]) -> tuple[int, list[str]]:
    for idx, row in enumerate(tbl[:3]):
        hits = sum(1 for c in row if c and _BOQ_HDR_KW.search(c))
        if hits >= 2 and len(row) >= 3:
            return idx, [c.strip() for c in row]
    return -1, []


def _is_vertical_datasheet(tbl: list[list[str]]) -> bool:
    if len(tbl) < 4:
        return False
    col0_hits = sum(1 for r in tbl if r and _VERT_PARAM_KW.search(r[0]))
    pump_row_hits = sum(1 for r in tbl[1:] if PUMP_LINE_RE.search(" ".join(r)))
    return col0_hits >= 2 and pump_row_hits <= 1


def _find_preceding_pump_heading(doc_text: str, tbl: list[list[str]]) -> Optional[str]:
    """Look right above a vertical table in doc.text for a 'DATA SHEET: ... Pump' heading."""
    anchor = next((c for r in tbl[:3] for c in r if c and len(c) > 3 and not re.match(r"^(?:parameter|sl|sr|unit|requirement)", c, re.I)), "")
    if not anchor or not doc_text:
        return None
    pos = doc_text.find(anchor)
    if pos <= 0:
        return None
    before_lines = doc_text[:pos].splitlines()[-6:]
    for ln in reversed(before_lines):
        if PUMP_LINE_RE.search(ln):
            return ln.strip()
    return None


def _enrich_boq_row(headers: list[str], row: list[str]) -> str:
    lines: list[str] = []
    for col_i, cell in enumerate(row):
        val = (cell or "").strip()
        if not val:
            continue
        hdr = headers[col_i] if col_i < len(headers) else ""
        if not hdr:
            lines.append(val)
            continue
        hdr_l = hdr.lower()
        if _PURE_NUM_RE.match(val):
            um = _HDR_UNIT_RE.search(hdr)
            if um:
                unit = (um.group(1) or um.group(2) or "").strip()
                lines.append(f"{hdr}: {val} {unit}")
                continue
            if re.search(r"qty|quantity|nos|w\+s|working|standby", hdr_l):
                lines.append(f"Quantity: {val}")
                continue
        if re.search(r"qty|quantity|w\+s|working|standby", hdr_l):
            lines.append(f"Quantity: {val}")
        elif re.search(r"liquid|fluid|medium|slurry", hdr_l):
            lines.append(f"Liquid handled: {val}")
        elif re.search(r"voltage|supply", hdr_l):
            lines.append(f"Voltage: {val}")
        elif re.search(r"standard|code", hdr_l):
            lines.append(f"Applicable Standards: {val}")
        elif re.search(r"make|vendor", hdr_l):
            lines.append(f"Approved Makes: {val}")
        elif re.search(r"seal", hdr_l):
            lines.append(f"Mechanical Seal: {val}")
        elif re.search(r"suction|npshr", hdr_l):
            lines.append(f"Suction: {val}")
        else:
            lines.append(f"{hdr}: {val}")
    return "\n".join(lines)


merge_pumps = _merge_pumps


def _format_vertical_table_lines(tbl: list[list[str]], val_col: int, unit_col: int = -1) -> str:
    out: list[str] = []
    for r in tbl:
        if not r or not r[0].strip():
            continue
        lbl = r[0].strip()
        val = r[val_col].strip() if val_col < len(r) else ""
        if not val or val == "-":
            continue
        unit = r[unit_col].strip() if 0 <= unit_col < len(r) else ""
        if unit and unit not in ("-", "—") and unit.lower() not in val.lower():
            out.append(f"{lbl}: {val} {unit}")
        else:
            out.append(f"{lbl}: {val}")
    return "\n".join(out)


def extract_pumps(docs: list[IngestedDocument], site: SiteWaterConditions) -> list[PumpSpec]:
    """Extract each pump type separately across tables, data sheets, and text sections."""
    pumps_by_key: dict[str, PumpSpec] = {}

    def add_candidate(name: str, block: str, src: str) -> None:
        clean_name = _clean_pump_name(name)
        if len(clean_name) < 4 or OTHER_EQUIP_RE.search(clean_name):
            return
        spec = _parse_pump_block(clean_name, block, src, None)
        has_signal = any([
            spec.flow_rate_m3hr is not None,
            spec.head_raw != NOT_STATED,
            spec.motor_rating_kw is not None,
            spec.qty_working is not None,
            bool(spec.tag_nos),
            spec.data_sheet_ref != NOT_STATED,
        ])
        if not has_signal:
            return
        key = pump_dedup_key(clean_name)
        if key in pumps_by_key:
            _merge_pumps(pumps_by_key[key], spec)
        else:
            pumps_by_key[key] = spec

    for d in docs:
        if d.is_reference_only or d.role == "corrigendum":
            continue

        # 1. Inspect structured tables (vertical Data Sheets & horizontal BOQs)
        for tbl in d.tables:
            if _is_vertical_datasheet(tbl):
                row0_l = [c.lower() for c in tbl[0]]
                unit_col = next((ci for ci, h in enumerate(row0_l) if h in ("unit", "units", "uom")), -1)
                # Detect multi-pump vertical table where columns >= 1 hold pump headings
                pump_cols = [
                    ci for ci, c in enumerate(tbl[0])
                    if ci > 0 and ci != unit_col and PUMP_LINE_RE.search(c)
                ]
                if len(pump_cols) >= 2:
                    for ci in pump_cols:
                        block = _format_vertical_table_lines(tbl[1:], ci, unit_col)
                        add_candidate(tbl[0][ci], block, d.filename)
                    continue

                # Single-pump vertical data sheet (possibly with header ["Parameter", "Requirement", "Unit"])
                head_match = PUMP_LINE_RE.search("\n".join(" ".join(r) for r in tbl[:4]))
                cand_title = head_match.group(0).title() if head_match else _find_preceding_pump_heading(d.text, tbl)
                if cand_title:
                    start_r = 1 if any(k in (tbl[0][0] or "").lower() for k in ("parameter", "particular", "sl", "sr", "item")) else 0
                    val_col = next((ci for ci in range(1, len(tbl[0])) if ci != unit_col), 1)
                    if unit_col == -1 and len(tbl[0]) >= 3:
                        unit_col = 2
                    block = cand_title + "\n" + _format_vertical_table_lines(tbl[start_r:], val_col, unit_col)
                    add_candidate(cand_title, block, d.filename)
                    continue

            # Horizontal BOQ / pump schedule rows
            hdr_idx, headers = _find_header_row(tbl)
            data_rows = tbl[hdr_idx + 1 :] if hdr_idx >= 0 else tbl
            for row in data_rows:
                row_line = " | ".join(c for c in row if c)
                if "pump" not in row_line.lower():
                    continue
                desc_cell = next((c.strip() for c in row[:3] if c and not re.fullmatch(r"[\d.]+", c.strip())), "")
                pm = PUMP_LINE_RE.search(row_line)
                if pm and not OTHER_EQUIP_RE.search(desc_cell):
                    name_cand = (
                        desc_cell
                        if desc_cell and re.search(r"pump", desc_cell, re.I) and len(desc_cell) < 68
                        else pm.group(0).title()
                    )
                    block = _enrich_boq_row(headers, row) if headers else row_line
                    add_candidate(name_cand, block, d.filename)

        # 2. Inspect text blocks around pump section headings
        if d.ext == ".xlsx":
            continue
        lines = d.text.splitlines()
        repeated_hdrs = _repeated_header_lines(lines)
        n_lines = len(lines)
        last_hit: tuple[str, int] = ("", -1)
        for idx, ln in enumerate(lines):
            if len(ln) >= 120 or "pump" not in ln.lower():
                continue
            s_ln = ln.strip()
            if (
                s_ln.startswith("---")
                or s_ln in repeated_hdrs
                or _PROP_KEY_RE.match(s_ln)
                or _SECTION_BREAK_RE.match(s_ln)
                or re.match(r"^(?:section|chapter|part|annexure|appendix|tender|nit|bid|volume)\b", s_ln, re.I)
                or re.search(r"\btechnical\s+data\s+sheets?\b", s_ln, re.I)
            ):
                continue
            pm = PUMP_LINE_RE.search(ln)
            if pm:
                p_key = pump_dedup_key(s_ln if len(s_ln) < 64 else pm.group(0))
                if p_key == last_hit[0] and idx <= last_hit[1]:
                    continue
                end = min(n_lines, idx + 65)
                win_lines: list[str] = []
                for wi in range(max(0, idx - 1), end):
                    wln = lines[wi]
                    ws = wln.strip()
                    if wi > idx:
                        if _SECTION_BREAK_RE.match(ws):
                            break
                        if OTHER_EQUIP_RE.search(wln) and "pump" not in wln.lower():
                            break
                        if wi > idx + 1 and not _PROP_KEY_RE.match(ws):
                            npm = PUMP_LINE_RE.search(wln)
                            if npm and len(ws) < 95 and pump_dedup_key(ws if len(ws) < 64 else npm.group(0)) != p_key:
                                # Only treat as a new pump heading if it starts a numbered/titled heading or has new tag/DS
                                if re.match(r"^(?:\d+(?:\.\d+)*[.)]?\s+|pump\s+type|data\s*sheet)", ws, re.I) or TAG_IN_LINE_RE.search(ws):
                                    break
                    win_lines.append(wln)
                window = "\n".join(win_lines)
                if not _PUMP_SIGNAL_RE.search(window):
                    continue
                if re.search(r"\b(?:contractor|bidder|employer|liquidated|arbitration|indemnif)\b", ln, re.I) and ":" not in ln and len(ln) > 48:
                    continue
                cand_name = (
                    s_ln
                    if len(s_ln) < 82 and not re.search(r"^(?:the|a|for|note)\b", s_ln, re.I)
                    else pm.group(0).title()
                )
                add_candidate(cand_name, window, d.filename)
                last_hit = (p_key, idx + 4)

    pumps = list(pumps_by_key.values())
    _resolve_cross_references(docs, pumps)
    return pumps


TAG_IN_LINE_RE = re.compile(r"\b(?:tag|ds-\d|pump\s+type\s+\d)\b", re.I)


def _resolve_cross_references(docs: list[IngestedDocument], pumps: list[PumpSpec]) -> None:
    """Resolve 'As per Clause X.Y / Annexure-Z' or general Standards/Makes sections across the pack."""
    if not pumps:
        return
    combined = "\n".join(d.text for d in docs if not d.is_reference_only and d.role != "water_quality")

    # Find tender-wide Approved Makes or Applicable Standards sections when individual pumps omit them
    global_makes: list[str] = []
    m_makes = re.search(r"(?:approved\s+(?:makes?|brands?|vendors?)|preferred\s+makes?)\s*(?:for\s+pumps?)?\s*[:=-]\s*([^\n;]{3,140})", combined, re.I)
    if m_makes:
        global_makes = [x.strip(" .") for x in re.split(r"[,/]", m_makes.group(1)) if x.strip(" .")]
    global_stds = list(dict.fromkeys(s.upper().replace("  ", " ") for s in STD_RE.findall(combined)))

    for p in pumps:
        if not p.approved_makes and global_makes:
            # Populate only if tender explicitly references makes/annexure or global approved list exists
            if any("make" in sr.lower() or "annex" in sr.lower() for sr in p.special_requirements) or re.search(r"approved\s+makes?.*pump", combined, re.I):
                p.approved_makes = global_makes
        if not p.applicable_standards and len(global_stds) <= 6 and re.search(r"as\s+per\s+(?:clause|section|annex)", combined, re.I):
            p.applicable_standards = global_stds


def _reconstruct_paragraphs(text: str, repeated_hdrs: set[str]) -> list[str]:
    """Join wrapped PDF lines into complete logical sentences/clauses before Part B extraction."""
    paras: list[str] = []
    buf: list[str] = []

    def flush() -> None:
        if buf:
            joined = re.sub(r"\s+", " ", " ".join(buf)).strip()
            if joined:
                paras.append(joined)
            buf.clear()

    clause_start_re = re.compile(
        r"^(?:\d+(?:\.\d+)*[.)]\s+|\([a-z0-9]+\)\s+|clause\s+\d+|section\s+[ivx0-9]+|[•*-]\s+)",
        re.I,
    )
    kv_colon_re = re.compile(r"^[A-Za-z][A-Za-z0-9 /()&-]{2,42}\s*[:=-]\s+\S")

    for raw_ln in text.splitlines():
        s = raw_ln.strip()
        if not s or s.startswith("---") or s in repeated_hdrs:
            flush()
            continue
        if _TECH_SPEC_LINE_RE.match(s):
            flush()
            continue
        if buf and (clause_start_re.match(s) or kv_colon_re.match(s)):
            if not re.search(r"\b(?:of|to|for|or|and|by|with|at|in|from)$", buf[-1], re.I):
                flush()
        buf.append(s)
        if s.endswith((".", ";")) and len(" ".join(buf)) >= 40:
            flush()

    flush()
    return paras


def extract_conditions(docs: list[IngestedDocument]) -> list[BidCondition]:
    """Dynamically extract & rank non-technical conditions (Part B) across any tender layout."""
    conds: list[BidCondition] = []
    seen_texts: set[str] = set()

    for d in docs:
        if d.is_reference_only or d.role == "water_quality" or not d.text:
            continue
        lines = d.text.splitlines()
        repeated = _repeated_header_lines(lines)
        for para in _reconstruct_paragraphs(d.text, repeated):
            if not _COND_QUICK_RE.search(para):
                continue
            # Split long multi-sentence paragraphs cleanly into individual requirements
            chunks = re.split(r"(?<=[.;])\s+(?=[A-Z0-9(])", para) if len(para) > 220 else [para]
            for ch in chunks:
                txt = re.sub(r"\s+", " ", ch).strip()
                if len(txt) < 12:
                    continue
                if _TECH_SPEC_LINE_RE.match(txt) and not re.search(r"penalty|liquidated|guarantee", txt, re.I):
                    continue
                if CRIT_KW.search(txt):
                    sev = "CRITICAL"
                elif HIGH_KW.search(txt):
                    sev = "HIGH"
                elif ROUTINE_KW.search(txt):
                    sev = "ROUTINE"
                elif re.search(r"\b(?:bidder|tenderer|contractor|supplier)\s+(?:shall|must|is required to)\b", txt, re.I):
                    sev = "HIGH"
                else:
                    continue

                sig = txt.lower()
                if sig in seen_texts:
                    continue
                seen_texts.add(sig)

                cat = _infer_category(txt)
                clause_m = re.search(r"\b(?:Clause|Cl\.?|Section|§)\s*([0-9]+(?:\.[0-9]+)*)", txt, re.I)
                conds.append(
                    BidCondition(
                        severity=sev,
                        category=cat,
                        text=txt,
                        clause_ref=f"Clause {clause_m.group(1)}" if clause_m else NOT_STATED,
                        source=d.filename,
                        numeric_inr=parse_inr(txt),
                    )
                )

    order = {"CRITICAL": 0, "HIGH": 1, "ROUTINE": 2}
    conds.sort(key=lambda c: order[c.severity])
    return conds


def _infer_category(text: str) -> str:
    t = text.lower()
    if any(k in t for k in ("site visit", "site-visit")):
        return "Site visit certificate"
    if any(k in t for k in ("land border", "gfr 144")):
        return "Land-border restriction"
    if any(k in t for k in ("emd", "earnest money", "bid security")):
        return "EMD / Bid security"
    if any(k in t for k in ("tender fee", "document fee", "cost of tender", "processing fee")):
        return "Tender fee"
    if any(k in t for k in ("pre-bid", "pre bid")):
        return "Pre-bid meeting"
    if any(k in t for k in ("due date", "submission", "deadline", "closing date", "last date")):
        return "Bid deadline"
    if any(k in t for k in ("power of attorney", "affidavit", "undertaking", "balance sheet", "gst", "pan", "cover-i", "test certificate", "documents")):
        return "Documents to submit"
    if any(k in t for k in ("eligibility", "turnover", "qualif", "experience", "similar work", "solvency", "net worth")):
        return "Eligibility & qualification"
    if any(k in t for k in ("performance security", "security deposit", "retention", "aps", "additional performance")):
        return "Performance security & retention"
    if any(k in t for k in ("efficiency", "power penalty", "liquidated damages", "penalty")):
        return "Penalties & LD"
    if any(k in t for k in ("make in india", "local content")):
        return "Make in India"
    if "payment" in t:
        return "Payment terms"
    if any(k in t for k in ("completion", "delivery", "commissioning")):
        return "Delivery & completion"
    if any(k in t for k in ("firm price", "escalation", "price variation", "taxes")):
        return "Pricing & taxes"
    if any(k in t for k in ("warranty", "dlp", "defect liability", "guarantee period")):
        return "Warranty & DLP"
    return "Commercial / Site term"
