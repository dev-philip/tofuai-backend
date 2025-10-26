# Ensemble = rules floor + LLM for recall/precision. If LLM fails/timeouts, you still get useful results.
# app/orchestrator/detector.py
import re, json, logging, os
from typing import Set
from .types import CaseEvent, DetectionResult, TaskType
from app.config import settings
import httpx

log = logging.getLogger(__name__)

_RULES: list[tuple[re.Pattern, TaskType]] = [
    (re.compile(r"\b(mri|x[- ]?ray|radiology|bill|itemized|records?)\b", re.I), "collect_records"),
    (re.compile(r"\b(call|text|let me know|update me|please confirm|follow up)\b", re.I), "client_comm"),
    (re.compile(r"\b(tender|policy limits|statute|case law|precedent|citation)\b", re.I), "legal_research"),
    (re.compile(r"\b(schedule|reschedule|deposition|mediation|check[- ]?in|appointment)\b", re.I), "schedule_event"),
    (re.compile(r"\b(attachment|attached|photo|pdf|invoice|statement|receipt|evidence)\b", re.I), "organize_evidence"),
]

LLM_URL = "https://api.openai.com/v1/chat/completions"
LLM_MODEL = "gpt-4o-mini"  # or your preferred JSON-capable model

def _rule_hits(text: str) -> Set[TaskType]:
    hits: Set[TaskType] = set()
    for pat, t in _RULES:
        if pat.search(text or ""):
            hits.add(t)
    return hits

async def _llm_detect(event: CaseEvent) -> DetectionResult | None:
    """
    Ask LLM for structured detection; return None on failure/timeouts.
    """
    headers = {
        "Authorization": f"Bearer {settings.OPENAI_API_KEY}",
        "Content-Type": "application/json",
    }
    system = (
        "You are a classifier for a plaintiff-side law firm. "
        "Decide if the message is actionable and which task types apply. "
        "Return ONLY strict JSON matching the schema."
    )
    schema = {
        "type":"object",
        "properties":{
            "actionable":{"type":"boolean"},
            "task_types":{"type":"array","items":{"type":"string","enum":[
                "collect_records","client_comm","legal_research","schedule_event","organize_evidence"
            ]}},
            "confidence":{"type":"number"},
            "why":{"type":"string"}
        },
        "required":["actionable","task_types","confidence"]
    }
    user = {
        "role":"user",
        "content": f"Channel: {event.channel}\nText: {event.text}\nAttachments: {len(event.attachments)}"
    }
    body = {
        "model": LLM_MODEL,
        "response_format": {"type":"json_schema","json_schema":{"name":"task_detect","schema":schema}},
        "messages":[{"role":"system","content":system}, user],
        "temperature": 0.0,
    }
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(LLM_URL, headers=headers, json=body)
            r.raise_for_status()
            data = r.json()
            js = json.loads(data["choices"][0]["message"]["content"])
            return DetectionResult(
                actionable=bool(js.get("actionable")),
                task_types=sorted(set(js.get("task_types", []))),
                confidence=float(js.get("confidence", 0.65)),
                rationale="llm_json_v1"
            )
    except Exception as e:
        log.warning(f"LLM detect failed: {e}")
        return None

async def detect_actionability(event: CaseEvent) -> DetectionResult:
    rules = _rule_hits(event.text)

    # ✅ Always propose Evidence Sorter when there are attachments,
    # even if the text doesn't mention them.
    if event.attachments:
        rules.add("organize_evidence")  # type: ignore[attr-defined]

    actionable = bool(rules)
    base_conf = 0.55 + 0.1 * len(rules) if actionable else 0.0

    # Try LLM to refine (optional; falls back cleanly)
    llm = None
    if settings.OPENAI_API_KEY:
        llm = await _llm_detect(event)

    if llm:
        # Ensemble merge: union of task types; confidence as max
        merged = sorted(set(llm.task_types) | rules)
        return DetectionResult(
            actionable=llm.actionable or bool(merged),
            task_types=merged,
            confidence=max(llm.confidence, base_conf),
            rationale="ensemble_v1"
        )

    return DetectionResult(
        actionable=actionable,
        task_types=sorted(rules),
        confidence=base_conf,
        rationale="rules_only_v1"
    )
