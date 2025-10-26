# app/orchestrator/types.py
from typing import Literal, List, Dict, Any, Optional
from pydantic import BaseModel, Field
from datetime import datetime

Channel = Literal["email","sms","portal","call"]
TaskType = Literal[
    "collect_records","client_comm","legal_research",
    "schedule_event","organize_evidence"
]

class CaseEvent(BaseModel):
    id: str
    case_id: str
    channel: Channel
    text: str
    attachments: List[str] = []
    meta: Dict[str, Any] = {}
    created_at: datetime = Field(default_factory=datetime.utcnow)

class DetectionResult(BaseModel):
    actionable: bool
    task_types: List[TaskType] = []
    confidence: float = 0.0
    rationale: str = "ensemble_v1"

class ProposedAction(BaseModel):
    specialist: Literal[
        "records_wrangler","client_comm_guru","legal_researcher",
        "voice_bot_scheduler","evidence_sorter"
    ]
    task_type: TaskType
    preview_markdown: str
    payload: Dict[str, Any]           # executor-ready structured data
    rationale: Dict[str, Any] = {}
