from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class MembershipApplicationCreate(BaseModel):
    name_with_initials: str = Field(min_length=2, max_length=80)
    first_name: str = Field(min_length=1, max_length=80)
    middle_name: Optional[str] = Field(default=None, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    phone: str = Field(min_length=13, max_length=13)
    student_id: str = Field(min_length=1, max_length=40)
    faculty: str = Field(min_length=2, max_length=160)
    academic_year: Literal["1st Year", "2nd Year", "3rd Year", "4th Year"]
    motivation: Optional[str] = Field(default=None, max_length=3000)

    @field_validator("student_id", "name_with_initials", "first_name", "last_name", "faculty")
    @classmethod
    def strip_required_strings(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank")
        return value

    @field_validator("middle_name", "motivation")
    @classmethod
    def strip_optional_strings(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("phone")
    @classmethod
    def validate_sri_lankan_mobile(cls, value: str) -> str:
        import re
        if not re.fullmatch(r"\\+94[0-9]{9}", value):
            raise ValueError("Enter a valid Sri Lankan mobile number in +94XXXXXXXXX format")
        return value


class MembershipApplicationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    student_id: str
    faculty: str
    academic_year: str
    motivation: Optional[str]
    status: Literal["pending", "approved", "rejected", "withdrawn"]
    review_note: Optional[str]
    submitted_at: datetime
    reviewed_at: Optional[datetime]


class MembershipApplicationStatus(BaseModel):
    application: MembershipApplicationRead
    member_role: Optional[str] = None
