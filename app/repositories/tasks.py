import uuid
from typing import List, Dict
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from sqlalchemy.orm import joinedload
from app.models.tasks import Task, ActionAudit
from datetime import datetime

async def create_tasks(session: AsyncSession, case_event_id: str, actions: List[Dict]) -> List[str]:
    ids: List[str] = []
    for a in actions:
        tid = str(uuid.uuid4())

        # 1) Insert Task
        t = Task(
            id=tid,
            case_event_id=case_event_id,
            specialist=a["specialist"],
            task_type=a["task_type"],
            status="proposed",
            preview_markdown=a["preview_markdown"],
            payload=a["payload"],
        )
        session.add(t)

        # 🔑 ensure Task row exists before inserting ActionAudit
        await session.flush()

        # 2) Insert ActionAudit referencing the now-persisted Task
        session.add(ActionAudit(
            id=str(uuid.uuid4()),
            task_id=tid,
            actor="system",
            action="create",
            snapshot=a,
        ))

        ids.append(tid)

    await session.commit()
    return ids

async def list_pending(session: AsyncSession) -> List[Task]:
    res = await session.execute(select(Task).where(Task.status == "proposed").order_by(Task.created_at.asc()))
    return list(res.scalars())

async def get_task(session: AsyncSession, task_id: str) -> Task | None:
    res = await session.execute(select(Task).where(Task.id == task_id).limit(1))
    return res.scalar_one_or_none()

async def approve_and_execute(session: AsyncSession, task: Task, approver: str, exec_fn) -> Task:
    # mark approved
    task.status = "approved"
    task.approved_by = approver
    task.approved_at = datetime.utcnow()
    await session.flush()

    # execute (call your executor; pass payload + trace meta)
    result = exec_fn(task.payload, meta={"case_id": task.case_event_id, "task_id": task.id})
    task.execution_result = result
    if result.get("ok"):
        task.status = "executed"

    session.add(ActionAudit(
        id=str(uuid.uuid4()),
        task_id=task.id,
        actor=approver,
        action="approve",
        snapshot={"payload": task.payload, "result": result}
    ))
    await session.commit()
    return task
