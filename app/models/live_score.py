from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class LiveScoreSession(Base):
    __tablename__ = "live_score_sessions"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    sport: Mapped[str] = mapped_column(String(100), nullable=False)
    stage: Mapped[str] = mapped_column(String(30), nullable=False)
    faculty_a_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("faculty_standings.id", ondelete="RESTRICT"), nullable=False)
    faculty_b_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("faculty_standings.id", ondelete="RESTRICT"), nullable=False)
    faculty_a_name: Mapped[str] = mapped_column(String(160), nullable=False)
    faculty_b_name: Mapped[str] = mapped_column(String(160), nullable=False)
    score_a: Mapped[str] = mapped_column(String(40), nullable=False, default="0")
    score_b: Mapped[str] = mapped_column(String(40), nullable=False, default="0")
    venue: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_by: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
