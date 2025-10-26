# app/domain/schemas.py
from pydantic import BaseModel, HttpUrl, Field
from typing import List, Optional, Dict, Literal
from datetime import datetime

class PortalAttachment(BaseModel):
    filename: str
    url: HttpUrl
    mime: Optional[str] = None
    size_bytes: Optional[int] = None

class PortalMessage(BaseModel):
    portal_user_id: str
    case_id: str
    message_id: str
    text: str = ""
    attachments: List[PortalAttachment] = []
    sent_at: datetime
    meta: Dict[str, str] = {}

Channel = Literal["email","sms","portal","call"]

class CaseEventOut(BaseModel):
    id: str
    case_id: str
    channel: Channel = "portal"
    created_at: datetime
    tasks_created: int
    orchestrator: Dict = Field(default_factory=dict)
