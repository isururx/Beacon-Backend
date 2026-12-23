from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class StandingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    faculty_key: str
    faculty_name: str
    short_name: str
    logo: str
    men_points: int
    women_points: int


class StandingUpdate(BaseModel):
    men_points: int = Field(ge=0)
    women_points: int = Field(ge=0)


class MatchCreate(BaseModel):
    sport: str = Field(min_length=1, max_length=100)
    match_date: datetime
    venue: str = Field(min_length=1, max_length=200)


class FacultyMatchPoints(BaseModel):
    faculty_id: UUID
    men_points: int = Field(ge=0)
    women_points: int = Field(ge=0)


class MatchComplete(BaseModel):
    faculty_points: list[FacultyMatchPoints] = Field(min_length=1)
    notes: str | None = None


class MatchUpdate(BaseModel):
    sport: str = Field(min_length=1, max_length=100)
    match_date: datetime
    venue: str = Field(min_length=1, max_length=200)
    faculty_points: list[FacultyMatchPoints] | None = None


class MatchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    sport: str
    category: str | None
    faculty_a: str | None
    faculty_b: str | None
    score_a: str | None
    score_b: str | None
    faculty_points: list[dict] | None
    match_date: datetime
    venue: str
    status: str
    notes: str | None


class LiveUpdateCreate(BaseModel):
    sport: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=200)
    description: str = ""
    venue: str = Field(min_length=1, max_length=200)
    score_home: str | None = None
    score_away: str | None = None
    status: str = Field(default="live", pattern="^(live|update)$")


class LiveUpdateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    sport: str
    title: str
    description: str
    venue: str
    score_home: str | None
    score_away: str | None
    status: str
    published_at: datetime
