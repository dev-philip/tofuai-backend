from __future__ import annotations
from datetime import datetime
from hashlib import sha256
from typing import Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_

# Alias ORM model to avoid confusion with Pydantic model
from app.models.case_event import CaseEvent as ORMCaseEvent

def _coerce_dt(dt_val) -> datetime:
    if isinstance(dt_val, datetime):
        return dt_val.replace(tzinfo=None)
    if isinstance(dt_val, str):
        s = dt_val.strip()
        if s.endswith("Z"):
            s = s[:-1]
        try:
            return datetime.fromisoformat(s).replace(tzinfo=None)
        except Exception:
            return datetime.utcnow().replace(tzinfo=None)
    return datetime.utcnow().replace(tzinfo=None)

def _dedupe_key(ev: Any) -> str:
    """
    Deterministic dedupe key. Use fields that identify the logical message.
    Adjust if your dedupe semantics differ.
    """
    # attachments may be list[str] or list[dict]; flatten to stable string
    atts = ev.attachments or []
    if isinstance(atts, (list, tuple)):
        flat = []
        for a in atts:
            if isinstance(a, dict):
                flat.append(a.get("path") or a.get("url") or a.get("filename") or str(a))
            else:
                flat.append(str(a))
        atts_str = "|".join(sorted(flat))
    else:
        atts_str = str(atts)

    parts = [
        str(getattr(ev, "id", "")),
        str(getattr(ev, "case_id", "")),
        str(getattr(ev, "channel", "")),
        _coerce_dt(getattr(ev, "created_at", datetime.utcnow())).isoformat(),
        (getattr(ev, "text", "") or "")[:512],  # cap long texts
        atts_str[:512],
    ]
    digest = sha256("||".join(parts).encode("utf-8")).hexdigest()  # 64 chars
    return digest

async def ensure_case_event(session: AsyncSession, pyd_ev) -> None:
    """
    Idempotently ensure a case_events row exists for this Pydantic CaseEvent.
    Inserts minimal row including required dedupe_key.
    If a row with same id OR same dedupe_key exists, do nothing.
    """
    dk = _dedupe_key(pyd_ev)

    # If a row already exists by id or dedupe_key, we're done.
    q = select(ORMCaseEvent).where(
        or_(ORMCaseEvent.id == pyd_ev.id, ORMCaseEvent.dedupe_key == dk)
    ).limit(1)
    res = await session.execute(q)
    if res.scalar_one_or_none():
        return

    ce = ORMCaseEvent(
        id=pyd_ev.id,
        case_id=pyd_ev.case_id,
        channel=pyd_ev.channel,
        text=pyd_ev.text,
        meta=pyd_ev.meta or {},
        created_at=_coerce_dt(pyd_ev.created_at),
        dedupe_key=dk,  # ✅ required
    )
    session.add(ce)
    await session.commit()
