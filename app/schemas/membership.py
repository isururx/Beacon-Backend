from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class MembershipApplicationCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=160)
    phone: Optional[str] = Field(default=None, max_length=30)
    student_id: str = Field(min_length=2, max_length=40)
    faculty: str = Field(min_length=2, max_length=160)
    academic_year: str = Field(min_length=1, max_length=30)
    motivation: str = Field(min_length=20, max_length=3000)


class MembershipApplicationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    student_id: str
    faculty: str
    academic_year: str
    motivation: str
    status: Literal["pending", "accepted", "rejected"]
    review_note: Optional[str]
    submitted_at: datetime
    reviewed_at: Optional[datetime]


class MembershipApplicationStatus(BaseModel):
    application: MembershipApplicationRead
    member_role: Optional[str] = None
