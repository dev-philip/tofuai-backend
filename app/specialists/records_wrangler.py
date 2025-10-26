# app/specialists/records_wrangler.py
from __future__ import annotations
from typing import List
import re
from app.orchestrator.types import CaseEvent, ProposedAction

PROVIDER_HINTS = [
    "adventhealth", "mayo", "kaiser", "baycare", "hca", "radiology", "er", "urgent care", "orthopedic"
]
DOC_HINTS = [
    ("itemized bill", r"\b(itemized|bill|billing|invoice)\b"),
    ("medical records", r"\b(record|chart|report|notes?)\b"),
    ("radiology report", r"\b(mri|x[- ]?ray|ct|radiology|imaging)\b"),
]

def _infer_providers(text: str) -> list[str]:
    t = text.lower()
    hits = []
    for p in PROVIDER_HINTS:
        if p in t:
            hits.append(p.title())
    return list(dict.fromkeys(hits)) or ["(infer)"]

def _infer_docs(text: str) -> list[str]:
    t = text.lower()
    docs = []
    for name, pat in DOC_HINTS:
        if re.search(pat, t):
            docs.append(name)
    return list(dict.fromkeys(docs)) or ["medical records", "itemized bill"]

async def plan_records_wrangler(event: CaseEvent) -> List[ProposedAction]:
    providers = _infer_providers(event.text or "")
    docs = _infer_docs(event.text or "")

    payload = {
        "case_id": event.case_id,
        "client_name": (event.meta or {}).get("client_name"),  # optional
        "client_dob":  (event.meta or {}).get("client_dob"),   # optional
        "providers": [{"name": p, "contact": None} for p in providers],
        "documents_requested": docs,
        "request_method": "email",      # or "fax"—can be edited at approval
        "follow_up_days": 7
    }

    preview = [
        "### Records Request Plan",
        f"- Providers: {', '.join(providers)}",
        f"- Documents: {', '.join(docs)}",
        f"- Method: {payload['request_method']} • Follow-up: {payload['follow_up_days']} days"
    ]
    preview_md = "\n".join(preview)

    return [ProposedAction(
        specialist="records_wrangler",
        task_type="collect_records",
        preview_markdown=preview_md,
        payload=payload,
        rationale={"v": "rw_v1", "autofilled": True}
    )]
