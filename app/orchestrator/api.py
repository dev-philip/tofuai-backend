# app/orchestrator/api.py
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Depends, Body
from pydantic import BaseModel
from typing import List, Dict, Optional
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession
from app.db import get_tidb_session as get_session

from app.orchestrator.executors import exec_client_comm, exec_evidence_sorter
from app.repositories.evidence import save_evidence_batch
from .types import CaseEvent, ProposedAction
from .detector import detect_actionability
from .router import route_to_specialists
from app.repositories.case_events import ensure_case_event

from app.repositories.records import create_records_request
from app.orchestrator.executors import exec_records_wrangler

# TiDB repos
from app.repositories.tasks import (
    create_tasks,
    list_pending,
    get_task,
    approve_and_execute,
)

api = APIRouter(prefix="/orchestrator", tags=["Orchestrator"])


# --- Optional: allow approver to tweak the payload before sending ---
class ApproveRequest(BaseModel):
    approver: str = "demo_user"
    # Optional overrides for client_comm payload
    to: Optional[str] = None
    subject: Optional[str] = None
    body: Optional[str] = None


@api.post("/ingest")
async def ingest(event: CaseEvent, session: AsyncSession = Depends(get_session)):
    # ✅ Ensure FK target exists when calling orchestrator directly
    await ensure_case_event(session, event)

    det = await detect_actionability(event)
    if not det.actionable:
        return {"actionable": False, "task_ids": [], "detector": det.model_dump()}

    actions: List[ProposedAction] = await route_to_specialists(event, det.task_types)
    action_dicts = [{
        "specialist": a.specialist,
        "task_type": a.task_type,
        "preview_markdown": a.preview_markdown,
        "payload": a.payload,
    } for a in actions]

    try:
        task_ids = await create_tasks(session, case_event_id=event.id, actions=action_dicts)
        return {"actionable": True, "task_ids": task_ids, "detector": det.model_dump()}
    except Exception as e:
        import logging
        logging.exception("orchestrator ingest failed")
        raise HTTPException(status_code=500, detail=f"Ingest failed: {e}")


@api.get("/tasks/pending")
async def pending(session: AsyncSession = Depends(get_session)):
    """
    List all proposed (pending) tasks from TiDB.
    """
    tasks = await list_pending(session)
    return [
        {
            "id": t.id,
            "case_event_id": t.case_event_id,
            "specialist": t.specialist,
            "task_type": t.task_type,
            "status": t.status,
            "preview_markdown": t.preview_markdown,
            "payload": t.payload,
            "created_at": t.created_at.isoformat(),
        }
        for t in tasks
    ]


@api.post("/tasks/{task_id}/approve")
async def approve(
    task_id: str,
    req: ApproveRequest = Body(default=ApproveRequest()),
    session: AsyncSession = Depends(get_session),
):
    t = await get_task(session, task_id)
    if not t:
        raise HTTPException(404, "task not found")
    if t.status != "proposed":
        raise HTTPException(409, "not in proposed state")

    # --- Client Communication Guru (SendGrid email) ---
    if t.specialist == "client_comm_guru":
        # optional overrides
        if req.to:
            t.payload["to"] = req.to
        if req.subject is not None:
            t.payload["subject"] = req.subject
        if req.body is not None:
            t.payload["body"] = req.body

        exec_fn = exec_client_comm
        t = await approve_and_execute(session, t, req.approver, exec_fn)
        return {
            "ok": True,
            "task": {
                "id": t.id,
                "status": t.status,
                "execution_result": t.execution_result,
                "approved_by": t.approved_by,
                "approved_at": t.approved_at.isoformat() if t.approved_at else None,
            },
        }

    # --- Evidence Sorter (normalize + label + persist) ---
    if t.specialist == "evidence_sorter":
        # Mark approved (no external side effects)
        t.status = "approved"
        t.approved_by = req.approver
        t.approved_at = datetime.utcnow()
        await session.flush()

        processed = 0
        saved = 0
        skipped = 0
        result = {"ok": False, "items": [], "error": None}

        try:
            # Execute locally (normalize / label files)
            raw = exec_evidence_sorter(t.payload, case_id=t.case_event_id, task_id=t.id)
            result = raw if isinstance(raw, dict) else {"ok": False, "items": [], "error": "invalid_result"}

            items = result.get("items") or []
            processed = len(items)

            # Keep only items without an 'error' and with required fields
            good = [
                it for it in items
                if isinstance(it, dict)
                and "stored_path" in it and "sha256" in it and "mime" in it and "bytes" in it
                and "error" not in it
            ]

            # De-dupe by sha256 (avoid saving duplicates for the same task)
            seen = set()
            deduped = []
            for it in good:
                sha = it.get("sha256")
                if sha in seen:
                    continue
                seen.add(sha)
                deduped.append(it)

            # Persist evidence items (only if we have good items)
            if deduped:
                await save_evidence_batch(
                    session,
                    case_id=t.case_event_id,
                    task_id=t.id,
                    items=deduped,
                )
                saved = len(deduped)

            skipped = processed - saved
            ok_flag = saved > 0 or bool(result.get("ok"))

            # Build final execution_result with a compact summary
            t.execution_result = {
                "ok": ok_flag,
                "summary": {"processed": processed, "saved": saved, "skipped": skipped},
                "items": deduped,             # return only saved items to the client
                "note": "Files normalized and labeled; saved only valid/unique items.",
                "raw_errors": [
                    it for it in items if isinstance(it, dict) and "error" in it
                ][:5],  # include up to 5 error stubs for debugging
            }

            if ok_flag:
                t.status = "executed"

        except Exception as e:
            # Never crash approval; surface error and keep task approved (not executed)
            t.execution_result = {
                "ok": False,
                "summary": {"processed": processed, "saved": saved, "skipped": skipped},
                "error": f"evidence_sorter failed: {type(e).__name__}: {str(e)}",
            }

        await session.commit()
        return {
            "ok": True,
            "task": {
                "id": t.id,
                "status": t.status,
                "execution_result": t.execution_result,
                "approved_by": t.approved_by,
                "approved_at": t.approved_at.isoformat() if t.approved_at else None,
            },
        }

    # --- Legal Researcher (memo already in payload; mark executed) ---
    if t.specialist == "legal_researcher":
        t.status = "approved"
        t.approved_by = req.approver
        t.approved_at = datetime.utcnow()
        await session.flush()

        memo = t.payload.get("memo")
        if memo is None:
            # Fallback so the UI still shows something meaningful
            memo = {
                "intro": t.payload.get("issue") or "Draft memo",
                "authorities": [],
                "risk_notes": [],
                "search_strings": [],
                "preview_only": True,
            }

        t.execution_result = {
            "ok": True,
            "memo": memo,
            "note": "Draft memo ready. Citations marked NEEDS_VERIFICATION until confirmed.",
        }
        t.status = "executed"
        await session.commit()
        return {
            "ok": True,
            "task": {
                "id": t.id,
                "status": t.status,
                "execution_result": t.execution_result,
                "approved_by": t.approved_by,
                "approved_at": t.approved_at.isoformat() if t.approved_at else None,
            },
        }

    # --- Records Wrangler (packet generation + DB row with follow-up due) ---
    if t.specialist == "records_wrangler":
        # mark approved
        t.status = "approved"
        t.approved_by = req.approver
        t.approved_at = datetime.utcnow()
        await session.flush()

        try:
            result = exec_records_wrangler(t.payload, case_id=t.case_event_id, task_id=t.id)
            t.execution_result = result

            if result.get("ok"):
                # persist request row (status=requested, due_at = now + follow_up_days)
                packet_path = result.get("packet_path") or ""
                await create_records_request(
                    session,
                    case_id=t.case_event_id,
                    task_id=t.id,
                    payload=t.payload,
                    packet_path=packet_path,
                )
                t.status = "executed"

        except Exception as e:
            t.execution_result = {
                "ok": False,
                "error": f"records_wrangler failed: {type(e).__name__}: {str(e)}",
            }

        await session.commit()
        return {
            "ok": True,
            "task": {
                "id": t.id,
                "status": t.status,
                "execution_result": t.execution_result,
                "approved_by": t.approved_by,
                "approved_at": t.approved_at.isoformat() if t.approved_at else None,
            },
        }

    # --- Default: approve + stub execute for other specialists (for now) ---
    exec_fn = (lambda payload, meta: {"ok": True, "note": "Executed stub"})
    t = await approve_and_execute(session, t, req.approver, exec_fn)
    return {
        "ok": True,
        "task": {
            "id": t.id,
            "status": t.status,
            "execution_result": t.execution_result,
            "approved_by": t.approved_by,
            "approved_at": t.approved_at.isoformat() if t.approved_at else None,
        },
    }