import uuid
from typing import List, Dict, Optional, Tuple
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_
from app.models.evidence import EvidenceItem

async def save_evidence_batch(session: AsyncSession, case_id: str, task_id: str, items: List[Dict]) -> List[str]:
    ids: List[str] = []
    for it in items:
        eid = str(uuid.uuid4())
        session.add(EvidenceItem(
            id=eid,
            case_id=case_id,
            task_id=task_id,
            src_path=it["src_path"],
            stored_path=it["stored_path"],
            mime=it["mime"],
            bytes=it["bytes"],
            sha256=it["sha256"],
            label_type=it.get("label_type","file"),
            date_of_service=it.get("date_of_service"),
            provider=it.get("provider"),
            extra=it.get("extra", {}),
        ))
        ids.append(eid)
    await session.commit()
    return ids

async def list_evidence(
    session: AsyncSession,
    *,
    case_id: str,
    label_type: Optional[str] = None,
    provider: Optional[str] = None,
    q: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
) -> Tuple[List[EvidenceItem], int]:
    conds = [EvidenceItem.case_id == case_id]
    if label_type:
        conds.append(EvidenceItem.label_type == label_type)
    if provider:
        conds.append(EvidenceItem.provider == provider)
    if q:
        like = f"%{q}%"
        conds.append(func.lower(EvidenceItem.stored_path).like(func.lower(like)))

    stmt = select(EvidenceItem).where(and_(*conds)).order_by(EvidenceItem.created_at.desc())
    count_stmt = select(func.count()).select_from(EvidenceItem).where(and_(*conds))

    total = (await session.execute(count_stmt)).scalar_one()
    offset = max(page - 1, 0) * page_size
    rows = (await session.execute(stmt.offset(offset).limit(page_size))).scalars().all()
    return rows, total

async def evidence_summary(session: AsyncSession, *, case_id: str) -> Dict:
    by_type = (await session.execute(
        select(EvidenceItem.label_type, func.count()).where(EvidenceItem.case_id == case_id).group_by(EvidenceItem.label_type)
    )).all()
    by_provider = (await session.execute(
        select(EvidenceItem.provider, func.count()).where(
            EvidenceItem.case_id == case_id, EvidenceItem.provider.is_not(None)
        ).group_by(EvidenceItem.provider)
    )).all()
    return {
        "by_type": [{"label_type": t, "count": c} for (t, c) in by_type],
        "by_provider": [{"provider": p, "count": c} for (p, c) in by_provider],
    }

async def get_evidence(session: AsyncSession, evidence_id: str) -> Optional[EvidenceItem]:
    res = await session.execute(select(EvidenceItem).where(EvidenceItem.id == evidence_id).limit(1))
    return res.scalar_one_or_none()
