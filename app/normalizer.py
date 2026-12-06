"""SI unit & Indian currency normalizers for hydraulic pump tender extraction."""

from __future__ import annotations

import re
from typing import Optional

# Flow conversion multipliers into m3/hr
FLOW_TO_M3HR = {
    "lps": 3.6,
    "l/s": 3.6,
    "lit/s": 3.6,
    "lit/sec": 3.6,
    "lpm": 0.06,
    "l/min": 0.06,
    "lph": 0.001,
    "l/hr": 0.001,
    "usgpm": 0.2271247,
    "gpm": 0.2271247,
    "igpm": 0.272765,
    "mld": 1000.0 / 24.0,
    "m3/hr": 1.0,
    "m³/hr": 1.0,
    "m3/h": 1.0,
    "m³/h": 1.0,
    "cum/hr": 1.0,
    "cum/h": 1.0,
    "cmh": 1.0,
    "kl/hr": 1.0,
    "klph": 1.0,
    "m3/s": 3600.0,
    "m³/s": 3600.0,
    "cum/s": 3600.0,
    "cumec": 3600.0,
    "m3/min": 60.0,
    "m³/min": 60.0,
}

# Pressure conversion factors into kPa
PRESSURE_TO_KPA = {
    "kg/cm2": 98.0665,
    "kg/cm²": 98.0665,
    "kgf/cm2": 98.0665,
    "kgf/cm²": 98.0665,
    "bar": 100.0,
    "kpa": 1.0,
    "mpa": 1000.0,
    "psi": 6.894757,
}

FLOW_RE = re.compile(
    r"(?<![A-Za-z0-9.])(?P<val>\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<unit>(?:m[³3]|cum)\s*/\s*(?:hr|h|s|min)|kl\s*/\s*hr|klph|cmh|usgpm|igpm|gpm|mld|lps|l/s|lit/sec|lit/s|lpm|l/min|lph|l/hr|cumec)\b",
    re.I,
)

HEAD_RE = re.compile(
    r"(?<![A-Za-z0-9.])(?P<val>\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<unit>kgf?\s*/\s*cm[²2]|mwc|mlc|kpa|mpa|bar|psi|ft|feet|mtrs?|metres?|meters?|m)\b",
    re.I,
)

POWER_RE = re.compile(
    r"(?<![A-Za-z0-9.])(?P<val>\d[\d,]*(?:\.\d+)?)\s*(?P<unit>kw|bhp|hp|mw)\b",
    re.I,
)

CURRENCY_RE = re.compile(
    r"(?:₹|rs\.?|inr|rupees)\s*(?P<val>\d[\d,]*(?:\.\d+)?)\s*(?P<scale>crores?|cr\.?|lakhs?|lacs?)?",
    re.I,
)

# Line-level label guards so sump elevations, pipe lengths, or seal-flush flows are not mistaken for duty point
_HEAD_LABEL_RE = re.compile(
    r"\b(?:total\s+(?:dynamic\s+)?head|tdh|rated\s+head|design\s+head|differential\s+head|"
    r"discharge\s+head|delivery\s+head|manometric\s+head|pump\s+head|head)\b",
    re.I,
)
_NON_HEAD_LINE_RE = re.compile(
    r"\b(?:sump|water\s+level|lwl|hwl|mwl|elevation|msl|npsh|submergence|pipe\s+length|"
    r"cable|flange|diameter|dia\b|clearance|depth|distance|altitude|ground\s+level|floor\s+level|"
    r"suction\s+lift|suction\s+head|static\s+suction)\b",
    re.I,
)
_FLOW_LABEL_RE = re.compile(r"\b(?:rated\s+flow|flow\s*rate|discharge|capacity|duty\s+flow|flow)\b", re.I)
_NON_FLOW_LINE_RE = re.compile(r"\b(?:seal\s+flush|cooling\s+water|gland\s+water|leakage|drain|bleed)\b", re.I)
_MOTOR_LABEL_RE = re.compile(r"\b(?:motor\s*(?:rating|power|kw|hp|size)?|driver\s*(?:rating|power)?|rated\s+motor)\b", re.I)
_NON_MOTOR_LINE_RE = re.compile(r"\b(?:absorbed\s+power|shaft\s+power|bkw|hydraulic\s+power|space\s+heater|aux(?:iliary)?)\b", re.I)


def _f(s: str) -> Optional[float]:
    try:
        return float(s.replace(",", ""))
    except (TypeError, ValueError):
        return None


def parse_flow(text: str) -> tuple[Optional[float], Optional[str]]:
    """Return (flow_m3hr, raw_match) from text, or (None, None)."""
    m = FLOW_RE.search(text or "")
    if not m:
        return None, None
    val = _f(m.group("val"))
    unit = re.sub(r"\s+", "", m.group("unit").lower()).replace("³", "3")
    factor = FLOW_TO_M3HR.get(unit)
    if val is None or factor is None:
        return None, None
    return round(val * factor, 3), m.group(0).strip()


def parse_head(text: str, sg: Optional[float] = None) -> tuple[Optional[float], Optional[str]]:
    """Return (head_m_of_liquid, raw_match) adjusted by specific gravity, or (None, None)."""
    m = HEAD_RE.search(text or "")
    if not m:
        return None, None
    val = _f(m.group("val"))
    if val is None:
        return None, None
    unit = re.sub(r"\s+", "", m.group("unit").lower()).replace("²", "2")
    if unit in PRESSURE_TO_KPA or unit == "mwc":
        if not isinstance(sg, (int, float)) or not 0 < sg < float("inf"):
            return None, m.group(0).strip()
    if unit in PRESSURE_TO_KPA:
        head_m = (val * PRESSURE_TO_KPA[unit]) / (9.80665 * sg)
    elif unit == "mwc":
        head_m = val / sg
    elif unit in ("ft", "feet"):
        head_m = val * 0.3048
    else:
        head_m = val
    return round(head_m, 3), m.group(0).strip()


def parse_power_kw(text: str) -> tuple[Optional[float], Optional[str]]:
    """Return (motor_kw, raw_match), converting HP/BHP/MW to kW."""
    m = POWER_RE.search(text or "")
    if not m:
        return None, None
    val = _f(m.group("val"))
    if val is None:
        return None, None
    unit = m.group("unit").lower()
    if unit in ("hp", "bhp"):
        kw = val * 0.7457
    elif unit == "mw":
        kw = val * 1000.0
    else:
        kw = val
    return round(kw, 3), m.group(0).strip()


def extract_rated_flow(block: str) -> tuple[Optional[float], Optional[str]]:
    """Extract primary pump flow rate from a multi-line block, preferring explicit flow lines."""
    lines = (block or "").splitlines()
    for ln in lines:
        if _FLOW_LABEL_RE.search(ln) and not _NON_FLOW_LINE_RE.search(ln):
            val, raw = parse_flow(ln)
            if val is not None:
                return val, raw
    for ln in lines:
        if not _NON_FLOW_LINE_RE.search(ln):
            val, raw = parse_flow(ln)
            if val is not None:
                return val, raw
    return None, None


def extract_rated_head(block: str, sg: Optional[float] = None) -> tuple[Optional[float], Optional[str]]:
    """Extract pump Total Dynamic Head from a multi-line block without grabbing levels or pipe lengths."""
    lines = (block or "").splitlines()
    # Pass 1: explicit head lines that are NOT suction lift / NPSH / water-level lines
    for ln in lines:
        if _HEAD_LABEL_RE.search(ln) and not _NON_HEAD_LINE_RE.search(ln):
            val, raw = parse_head(ln, sg=sg)
            if raw is not None:
                return val, raw
    # Pass 2: short comma-separated clauses inside a single BOQ line (e.g. "Flow: 125 LPS, Head: 4.2 kg/cm2")
    for ln in lines:
        if _HEAD_LABEL_RE.search(ln):
            for seg in re.split(r"[,;|]", ln):
                if _HEAD_LABEL_RE.search(seg) and not _NON_HEAD_LINE_RE.search(seg):
                    val, raw = parse_head(seg, sg=sg)
                    if raw is not None:
                        return val, raw
    # Pass 3: unlabeled lines only if they contain no non-head dimension keywords
    for ln in lines:
        if not _NON_HEAD_LINE_RE.search(ln):
            val, raw = parse_head(ln, sg=sg)
            if val is not None:
                return val, raw
    return None, None


def extract_motor_kw(block: str) -> tuple[Optional[float], Optional[str]]:
    """Extract motor rating from a multi-line block, preferring rated motor over shaft/absorbed kW."""
    lines = (block or "").splitlines()
    for ln in lines:
        if _MOTOR_LABEL_RE.search(ln) and not _NON_MOTOR_LINE_RE.search(ln):
            val, raw = parse_power_kw(ln)
            if val is not None:
                return val, raw
    for ln in lines:
        if not _NON_MOTOR_LINE_RE.search(ln):
            val, raw = parse_power_kw(ln)
            if val is not None:
                return val, raw
    return None, None


def parse_inr(text: str) -> Optional[float]:
    """Parse Indian currency expressions (Rs., INR, ₹, Lakhs, Crores) into INR float."""
    m = CURRENCY_RE.search(text or "")
    if not m:
        return None
    val = _f(m.group("val"))
    if val is None:
        return None
    scale = (m.group("scale") or "").lower()
    if scale.startswith("cr"):
        val *= 10_000_000.0
    elif scale.startswith("la"):
        val *= 100_000.0
    return round(val, 2)
