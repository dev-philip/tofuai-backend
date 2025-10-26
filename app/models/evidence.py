from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy import String, DateTime, JSON, Text, Integer, ForeignKey
from datetime import datetime
from app.db import Base

class EvidenceItem(Base):
    __tablename__ = "evidence_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)  # uuid
    case_id: Mapped[str] = mapped_column(String(100), index=True)
    task_id: Mapped[str] = mapped_column(String(36), ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True, index=True)

    # File metadata
    src_path: Mapped[str] = mapped_column(Text)        # original source (as received)
    stored_path: Mapped[str] = mapped_column(Text)     # normalized path we store under UPLOAD_ROOT
    mime: Mapped[str] = mapped_column(String(128))
    bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)

    # Labels (simple heuristics / OCR-lite)
    label_type: Mapped[str] = mapped_column(String(64))            # e.g., "image", "pdf", "bill"
    date_of_service: Mapped[str | None] = mapped_column(String(10), nullable=True)  # "YYYY-MM-DD" if found
    provider: Mapped[str | None] = mapped_column(String(128), nullable=True)

    extra: Mapped[dict] = mapped_column(JSON, default={})
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
