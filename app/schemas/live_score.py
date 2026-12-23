from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


STAGES = ("Qualifiers", "Quarter-finals", "Semi-finals", "Finals")


class LiveScoreActivate(BaseModel):
    sport: str = Field(min_length=1, max_length=100)
    stage: str = Field(pattern="^(Qualifiers|Quarter-finals|Semi-finals|Finals)$")
    faculty_a_id: UUID
    faculty_b_id: UUID
    venue: str = Field(default="", max_length=200)


class LiveScoreAdjust(BaseModel):
    side: str = Field(pattern="^(a|b)$")
    delta: int = Field(ge=-99, le=99)


class LiveScoreSet(BaseModel):
    score_a: int = Field(ge=0, le=999)
    score_b: int = Field(ge=0, le=999)


class LiveScoreRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    sport: str
    stage: str
    faculty_a_id: UUID
    faculty_b_id: UUID
    faculty_a_name: str
    faculty_b_name: str
    score_a: int
    score_b: int
    venue: str
    is_active: bool
    updated_at: datetime
