# app/routers/evidence.py
from __future__ import annotations
from fastapi import APIRouter, Depends, HTTPException, Query
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession
from app.db import get_tidb_session as get_session
from app.repositories.evidence import list_evidence, evidence_summary, get_evidence

router = APIRouter(prefix="/evidence", tags=["Evidence"])

@router.get("/items")
async def list_items(
    case_id: str = Query(..., description="Case ID to filter by"),
    label_type: Optional[str] = Query(None),
    provider: Optional[str] = Query(None),
    q: Optional[str] = Query(None, description="Search in stored_path"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
):
    rows, total = await list_evidence(
        session,
        case_id=case_id,
        label_type=label_type,
        provider=provider,
        q=q,
        page=page,
        page_size=page_size,
    )
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "id": r.id,
                "case_id": r.case_id,
                "task_id": r.task_id,
                "stored_path": r.stored_path,
                "src_path": r.src_path,
                "mime": r.mime,
                "bytes": r.bytes,
                "sha256": r.sha256,
                "label_type": r.label_type,
                "date_of_service": r.date_of_service,
                "provider": r.provider,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
    }

@router.get("/items/{evidence_id}")
async def item_detail(evidence_id: str, session: AsyncSession = Depends(get_session)):
    r = await get_evidence(session, evidence_id)
    if not r:
        raise HTTPException(404, "evidence not found")
    return {
        "id": r.id,
        "case_id": r.case_id,
        "task_id": r.task_id,
        "stored_path": r.stored_path,
        "src_path": r.src_path,
        "mime": r.mime,
        "bytes": r.bytes,
        "sha256": r.sha256,
        "label_type": r.label_type,
        "date_of_service": r.date_of_service,
        "provider": r.provider,
        "extra": r.extra,
        "created_at": r.created_at.isoformat(),
    }

@router.get("/summary")
async def summary(case_id: str, session: AsyncSession = Depends(get_session)):
    return await evidence_summary(session, case_id=case_id)
