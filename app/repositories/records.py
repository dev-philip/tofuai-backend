import uuid
from datetime import datetime, timedelta
from typing import Dict
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.models.records import RecordsRequest

async def create_records_request(session: AsyncSession, *, case_id: str, task_id: str, payload: Dict, packet_path: str) -> str:
    req_id = str(uuid.uuid4())
    due_at = datetime.utcnow() + timedelta(days=int(payload.get("follow_up_days", 7)))
    rr = RecordsRequest(
        id=req_id,
        case_id=case_id,
        task_id=task_id,
        providers={"items": payload.get("providers", [])},
        documents_requested=payload.get("documents_requested", []),
        request_method=payload.get("request_method", "email"),
        packet_path=packet_path,
        status="requested",
        follow_up_days=int(payload.get("follow_up_days", 7)),
        due_at=due_at,
    )
    session.add(rr)
    await session.commit()
    return req_id

async def get_records_request(session: AsyncSession, req_id: str) -> RecordsRequest | None:
    res = await session.execute(select(RecordsRequest).where(RecordsRequest.id == req_id).limit(1))
    return res.scalar_one_or_none()
