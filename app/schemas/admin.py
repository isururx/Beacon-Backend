from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ApplicantSummary(BaseModel):
    id: UUID
    email: str
    name_with_initials: str
    first_name: str
    middle_name: Optional[str] = None
    last_name: str
    phone: str
    student_id: str
    faculty: str
    academic_year: str
    motivation: Optional[str] = None
    status: str
    submitted_at: datetime


class ApplicationDecision(BaseModel):
    rejection_reason: Optional[str] = Field(default=None, min_length=1, max_length=2000)


class FunctionAssignmentCreate(BaseModel):
    member_id: UUID


class FunctionAssignmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    function_id: UUID
    member_id: UUID
    assigned_by: Optional[UUID] = None
    assigned_by_admin_id: Optional[UUID] = None
    created_at: datetime


class FunctionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    key: str
    name: str
    description: str
    is_active: bool
