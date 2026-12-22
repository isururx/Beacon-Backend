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
    category: str = Field(pattern="^(men|women)$")
    faculty_a: str = Field(min_length=1, max_length=160)
    faculty_b: str = Field(min_length=1, max_length=160)
    match_date: datetime
    venue: str = Field(min_length=1, max_length=200)
    notes: str | None = None


class MatchComplete(BaseModel):
    score_a: str = Field(min_length=1, max_length=80)
    score_b: str = Field(min_length=1, max_length=80)
    notes: str | None = None


class MatchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    sport: str
    category: str
    faculty_a: str
    faculty_b: str
    score_a: str | None
    score_b: str | None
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
