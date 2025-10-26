# app/models/case_event.py
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import String, Integer, DateTime, ForeignKey, JSON, Text, Boolean
from datetime import datetime
from app.db import Base

class CaseEvent(Base):
    __tablename__ = "case_events"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)   # e.g., "portal:pm_123"
    case_id: Mapped[str] = mapped_column(String(64), index=True)
    channel: Mapped[str] = mapped_column(String(16), index=True)     # "portal"
    text: Mapped[str] = mapped_column(Text)
    meta: Mapped[dict] = mapped_column(JSON, default={})
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    dedupe_key: Mapped[str] = mapped_column(String(64), unique=True, index=True)

    attachments: Mapped[list["Attachment"]] = relationship(
        "Attachment", back_populates="case_event", cascade="all, delete-orphan"
    )

class Attachment(Base):
    __tablename__ = "attachments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_event_id: Mapped[str] = mapped_column(ForeignKey("case_events.id", ondelete="CASCADE"))
    filename: Mapped[str] = mapped_column(String(255))
    mime: Mapped[str] = mapped_column(String(100))
    bytes: Mapped[int] = mapped_column(Integer, default=0)
    stored_path: Mapped[str] = mapped_column(String(512))            # e.g., "/var/app/uploads/CASE-5001/..."
    checksum_sha256: Mapped[str] = mapped_column(String(64))
    is_local: Mapped[bool] = mapped_column(Boolean, default=True)

    case_event: Mapped[CaseEvent] = relationship("CaseEvent", back_populates="attachments")
