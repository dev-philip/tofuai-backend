from typing import List
from app.orchestrator.types import CaseEvent, ProposedAction

def plan_evidence(event: CaseEvent) -> List[ProposedAction]:
    """
    Propose organizing any attachments on this CaseEvent.
    Payload only needs the source paths/URLs; executor will fetch/normalize if needed.
    """
    if not event.attachments:
        return []

    preview = f"### Evidence Organization\n- Files: {len(event.attachments)}\n- Labels: OCR-lite → type/date/provider"
    payload = {"files": [{"src": u} for u in event.attachments]}
    return [ProposedAction(
        specialist="evidence_sorter",
        task_type="organize_evidence",
        preview_markdown=preview,
        payload=payload,
        rationale={"pipeline":"hash+mime+regex_date+provider_heuristics"}
    )]
