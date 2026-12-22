from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class FacultyStanding(Base):
    __tablename__ = "faculty_standings"
    __table_args__ = (UniqueConstraint("faculty_key", name="uq_faculty_standings_faculty_key"),)

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    faculty_key: Mapped[str] = mapped_column(String(80), nullable=False)
    faculty_name: Mapped[str] = mapped_column(String(160), nullable=False)
    short_name: Mapped[str] = mapped_column(String(30), nullable=False)
    logo: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    men_points: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    women_points: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class SportsMatch(Base):
    __tablename__ = "sports_matches"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    sport: Mapped[str] = mapped_column(String(100), nullable=False)
    category: Mapped[str | None] = mapped_column(String(10), nullable=True)
    faculty_a: Mapped[str | None] = mapped_column(String(160), nullable=True)
    faculty_b: Mapped[str | None] = mapped_column(String(160), nullable=True)
    score_a: Mapped[str | None] = mapped_column(String(80), nullable=True)
    score_b: Mapped[str | None] = mapped_column(String(80), nullable=True)
    faculty_points: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    match_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    venue: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="upcoming")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class SportsLiveUpdate(Base):
    __tablename__ = "sports_live_updates"

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid4)
    sport: Mapped[str] = mapped_column(String(100), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    venue: Mapped[str] = mapped_column(String(200), nullable=False)
    score_home: Mapped[str | None] = mapped_column(String(80), nullable=True)
    score_away: Mapped[str | None] = mapped_column(String(80), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="live")
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
