"""Optional LLM-assisted extraction for unconventional tender layouts (Gemini or OpenAI-compatible)."""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Optional

import requests

from .ingestion import IngestedDocument

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a senior pump sales engineer extracting tender requirements into strict JSON.
RULES:
1. Extract ONLY facts explicitly stated in the tender documents.
2. If any value is not explicitly stated, set string fields to "NOT STATED IN TENDER" and numeric fields to null. NEVER guess or invent values.
3. Isolate non-pump equipment (valves, cranes, blowers, electrical panels, instruments, tanks) into "other_equipment", never inside "pumps".
4. Convert flow rates to m3/hr (flow_rate_m3hr) and head/pressure to metres of liquid (head_m) while preserving raw strings (flow_rate_raw, head_raw). Never assume specific gravity; leave head_m null for pressure or metres of water when liquid density is unstated.
5. Classify bid conditions by severity: "CRITICAL" (disqualification risks, eligibility, mandatory deposits/deadlines/documents), "HIGH" (penalties, performance security, validity), or "ROUTINE" (payment, warranty, delivery, standard legal terms).

Return ONLY valid JSON matching:
{
  "tender_title": "string",
  "bid_due_date": "string",
  "pumps": [{
    "pump_name": "string",
    "pump_type": "string",
    "data_sheet_ref": "string",
    "tag_nos": ["string"],
    "qty_working": int|null,
    "qty_standby": int|null,
    "flow_rate_m3hr": float|null,
    "flow_rate_raw": "string",
    "head_m": float|null,
    "head_raw": "string",
    "motor_rating_kw": float|null,
    "motor_raw": "string",
    "npsh_required_m": float|null,
    "efficiency_pct": float|null,
    "speed_rpm": float|null,
    "liquid_temp_c": float|null,
    "suction_conditions": "string",
    "liquid_handled": "string",
    "specific_gravity": float|null,
    "moc": {"casing": "string", "impeller": "string", "shaft": "string", "seal": "string", "bearings": "string"},
    "voltage_supply": "string",
    "starting_method": "string",
    "applicable_standards": ["string"],
    "approved_makes": ["string"],
    "special_requirements": ["string"]
  }],
  "conditions": [{"severity": "CRITICAL|HIGH|ROUTINE", "category": "string", "text": "string", "clause_ref": "string", "source": "string"}],
  "other_equipment": [{"name": "string", "qty": int|null}]
}"""

_ROLE_PRIORITY = {
    "corrigendum": 0,
    "boq": 1,
    "water_quality": 2,
    "site_data": 3,
    "drawing": 4,
    "nit_main": 5,
    "general": 6,
}


def _select_salient_text(text: str, budget: int) -> str:
    """Keep opening summary + relevant technical/commercial passages rather than blindly truncating at char 8000."""
    if len(text) <= budget:
        return text
    head_part = text[: min(6000, budget // 3)]
    remaining = budget - len(head_part)
    tail_chunks: list[str] = []
    used = 0
    key_re = re.compile(
        r"pump|flow|head|kw|hp|moc|casing|impeller|emd|eligibility|turnover|due\s+date|penalty|payment|warranty|corrigend|data\s*sheet",
        re.I,
    )
    for para in text[len(head_part) :].split("\n\n"):
        if key_re.search(para):
            if used + len(para) + 2 > remaining:
                break
            tail_chunks.append(para)
            used += len(para) + 2
    return head_part + "\n\n...\n\n" + "\n\n".join(tail_chunks)


def _build_corpus(docs: list[IngestedDocument], max_chars: int = 65000) -> str:
    ordered = sorted((d for d in docs if not d.is_reference_only), key=lambda d: _ROLE_PRIORITY.get(d.role, 9))
    if not ordered:
        return ""
    per_doc_budget = max(8000, max_chars // max(1, len(ordered)))
    chunks: list[str] = []
    used = 0
    for d in ordered:
        header = f"\n=== FILE: {d.filename} (role: {d.role}) ===\n"
        body = _select_salient_text(d.text, per_doc_budget)
        part = header + body
        if used + len(part) > max_chars:
            avail = max_chars - used
            if avail > 600:
                chunks.append(part[:avail])
            break
        chunks.append(part)
        used += len(part)
    return "\n".join(chunks)


def _extract_json(text: str) -> Optional[dict[str, Any]]:
    m = re.search(r"\{[\s\S]*\}", text or "")
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


def extract_with_ai(docs: list[IngestedDocument], options: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Run optional Gemini or OpenAI-compatible extraction; returns None if unconfigured or on error."""
    gemini_key = (options.get("gemini_key") or "").strip()
    openai_key = (options.get("openai_key") or "").strip()
    if not gemini_key and not openai_key:
        return None

    corpus = _build_corpus(docs, max_chars=70000 if gemini_key else 45000)
    if not corpus.strip():
        return None

    prompt = SYSTEM_PROMPT + "\n\nTENDER PACK EXCERPTS:\n" + corpus

    if gemini_key:
        try:
            from google import genai
            client = genai.Client(api_key=gemini_key)
            resp = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
            parsed = _extract_json(getattr(resp, "text", "") or "")
            if parsed:
                return parsed
        except Exception as e:  # noqa: BLE001
            logger.warning("Gemini extraction skipped/failed: %s", e)

    if openai_key:
        base_url = (options.get("openai_base_url") or "https://api.openai.com/v1").rstrip("/")
        model = (options.get("openai_model") or "gpt-4o-mini").strip()
        try:
            r = requests.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {openai_key}", "Content-Type": "application/json"},
                json={
                    "model": model,
                    "temperature": 0,
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": "TENDER PACK EXCERPTS:\n" + corpus},
                    ],
                },
                timeout=45,
            )
            r.raise_for_status()
            content = r.json()["choices"][0]["message"]["content"]
            return _extract_json(content)
        except Exception as e:  # noqa: BLE001
            logger.warning("OpenAI-compatible extraction skipped/failed: %s", e)

    return None
