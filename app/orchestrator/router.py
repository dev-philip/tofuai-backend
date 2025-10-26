# app/orchestrator/router.py
from typing import List, Dict, Callable, Union, Awaitable
import asyncio

from .types import CaseEvent, ProposedAction, TaskType
from app.specialists.evidence_sorter import plan_evidence
from app.specialists.client_comm import plan_client_comm
from app.specialists.legal_research import plan_legal_research as plan_legal_research_ai
from app.specialists.records_wrangler import plan_records_wrangler


# ---- Specialist planners (stubs that run today) ----
# def plan_records_wrangler(event: CaseEvent) -> List[ProposedAction]:
#     missing = []
#     if "mri" in event.text.lower():
#         missing += ["MRI report", "Itemized bill"]
#     preview = "### Records Request Plan\n- Docs: " + (", ".join(missing) or "medical records + itemized bill")
#     payload = {
#         "requests": [{
#             "provider": "(infer)",
#             "documents_requested": missing or ["records", "itemized bill"],
#             "follow_up_days": 7
#         }]
#     }
#     return [ProposedAction(
#         specialist="records_wrangler",
#         task_type="collect_records",
#         preview_markdown=preview,
#         payload=payload,
#         rationale={"v": "stub"}
#     )]

# def plan_legal_research(event: CaseEvent) -> List[ProposedAction]:
#     preview = "### Research Plan\n- Issue: policy limits tender response\n- Return 3–5 authorities."
#     payload = {"venue": "infer", "issue": "policy limits tender timing/response", "fact_pattern": event.text[:500]}
#     return [ProposedAction(
#         specialist="legal_researcher",
#         task_type="legal_research",
#         preview_markdown=preview,
#         payload=payload,
#         rationale={"v": "stub"}
#     )]

def plan_scheduler(event: CaseEvent) -> List[ProposedAction]:
    preview = "### Scheduling Plan\n- Propose 2–3 slots next 7 business days (9–5 ET)."
    payload = {"party": "client", "purpose": "checkin", "constraints": {"window_days": 7, "hours": "09:00-17:00", "tz": "America/New_York"}}
    return [ProposedAction(
        specialist="voice_bot_scheduler",
        task_type="schedule_event",
        preview_markdown=preview,
        payload=payload,
        rationale={"v": "stub"}
    )]

def plan_evidence(event: CaseEvent) -> List[ProposedAction]:
    if not event.attachments:
        return []
    preview = f"### Evidence Organization\n- Files: {len(event.attachments)}\n- Labels: OCR → type/date/provider"
    payload = {"files": [{"src": u} for u in event.attachments]}
    return [ProposedAction(
        specialist="evidence_sorter",
        task_type="organize_evidence",
        preview_markdown=preview,
        payload=payload,
        rationale={"v": "stub"}
    )]

# Functions may be sync OR async:
Planner = Callable[[CaseEvent], Union[List[ProposedAction], Awaitable[List[ProposedAction]]]]

REGISTRY: Dict[TaskType, Planner] = {
    "collect_records":   plan_records_wrangler,
    "client_comm":       plan_client_comm,       # async
    "legal_research":    plan_legal_research_ai,
    "schedule_event":    plan_scheduler,
    "organize_evidence": plan_evidence,
}

async def route_to_specialists(event: CaseEvent, task_types: List[TaskType]) -> List[ProposedAction]:
    actions: List[ProposedAction] = []
    for t in task_types:
        fn = REGISTRY.get(t)
        if not fn:
            continue
        res = fn(event)
        if asyncio.iscoroutine(res):
            res = await res  # type: ignore
        actions.extend(res)  # type: ignore
    return actions