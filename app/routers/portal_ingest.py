from fastapi import APIRouter, Request, HTTPException, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from datetime import datetime

from app.db import get_tidb_session as get_session
from app.domain.schemas import PortalMessage, CaseEventOut
from app.models.case_event import CaseEvent, Attachment
from app.services.security import verify_hmac
from app.services.storage import store_external_file
from app.services.dedupe import content_hash
from app.services.orchestrator_client import call_orchestrator

import os, json, asyncio

router = APIRouter()
PORTAL_SECRET = os.getenv("PORTAL_WEBHOOK_SECRET", "dev-secret")

@router.post("/ingest/portal/message", response_model=CaseEventOut)
async def portal_message(request: Request, session: AsyncSession = Depends(get_session)):
    raw = await request.body()
    sig = request.headers.get("X-Portal-Signature")
    if not verify_hmac(sig, raw, PORTAL_SECRET):
        raise HTTPException(status_code=401, detail="Invalid signature")

    msg = PortalMessage.model_validate_json(raw)
    dedupe_key = content_hash(msg.case_id, msg.message_id, msg.text)

    # dedupe: check if we already saw it
    exists = await session.scalar(select(CaseEvent).where(CaseEvent.dedupe_key == dedupe_key))
    if exists:
        return CaseEventOut(
            id=exists.id, case_id=exists.case_id, channel="portal",
            created_at=exists.created_at, tasks_created=0, orchestrator={"deduped": True}
        )

    # Persist CaseEvent
    event_id = f"portal:{msg.message_id}"
    ce = CaseEvent(
        id=event_id,
        case_id=msg.case_id,
        channel="portal",
        text=msg.text,
        meta={"portal_user_id": msg.portal_user_id, "sent_at": msg.sent_at.isoformat(), **msg.meta},
        created_at=datetime.utcnow(),
        dedupe_key=dedupe_key,
    )
    session.add(ce)
    await session.flush()

    # Re-host attachments (in parallel)
    tasks = []
    for a in msg.attachments:
        tasks.append(store_external_file(msg.case_id, a.filename, str(a.url)))
    stored = await asyncio.gather(*tasks, return_exceptions=False)

    for (a, (stored_path, checksum, size)) in zip(msg.attachments, stored):
        session.add(Attachment(
            case_event_id=event_id,
            filename=a.filename,
            mime=a.mime or "application/octet-stream",
            bytes=size,
            stored_path=stored_path,
            checksum_sha256=checksum,
            is_local=True,
        ))

    await session.commit()

    # Hand off to Orchestrator
    case_event_json = {
        "id": event_id,
        "case_id": msg.case_id,
        "channel": "portal",
        "text": msg.text,
        "attachments": [s[0] for s in stored],    # local paths; your orchestrator can accept paths
        "meta": {"portal_user_id": msg.portal_user_id, "sent_at": msg.sent_at.isoformat()},
        "created_at": datetime.utcnow().isoformat()
    }
    orchestration = await call_orchestrator(case_event_json)

    # Optional: count tasks from orchestrator response
    tasks_created = len(orchestration.get("task_ids", []))

    return CaseEventOut(
        id=event_id,
        case_id=msg.case_id,
        channel="portal",
        created_at=ce.created_at,
        tasks_created=tasks_created,
        orchestrator=orchestration,
    )
