from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy import String, DateTime, JSON, Text, Integer, ForeignKey
from datetime import datetime
from app.db import Base

class RecordsRequest(Base):
    __tablename__ = "records_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(100), index=True)
    task_id: Mapped[str] = mapped_column(String(36), ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True, index=True)

    providers: Mapped[dict] = mapped_column(JSON)                 # [{"name":..., "contact":...}, ...]
    documents_requested: Mapped[list] = mapped_column(JSON)       # ["medical records","itemized bill"]
    request_method: Mapped[str] = mapped_column(String(16))       # "email" | "fax" | "mail"
    packet_path: Mapped[str] = mapped_column(Text)                # folder with generated files
    status: Mapped[str] = mapped_column(String(24), index=True, default="requested")  # requested|follow_up_due|received|error

    follow_up_days: Mapped[int] = mapped_column(Integer, default=7)
    due_at: Mapped[datetime] = mapped_column(DateTime, index=True)  # follow-up due

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
