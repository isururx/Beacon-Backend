from datetime import datetime, timezone
from html import escape
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin
from app.core.database import get_db
from app.core.config import settings
from app.models.admin import Admin, AdminAuditLog
from app.models.membership_application import MembershipApplication
from app.models.user_profile import UserProfile
from app.services.email import send_email, smtp_is_configured

router = APIRouter()


class MemberUpdate(BaseModel):
    first_name: str = Field(min_length=1, max_length=80)
    middle_name: str | None = Field(default=None, max_length=80)
    last_name: str = Field(min_length=1, max_length=80)
    phone: str = Field(min_length=7, max_length=13)
    student_id: str = Field(min_length=1, max_length=40)
    faculty: str = Field(min_length=1, max_length=160)
    academic_year: str = Field(min_length=1, max_length=30)


class MemberStatusUpdate(BaseModel):
    account_status: str


class EmailTestRequest(BaseModel):
    recipient: str = Field(min_length=5, max_length=320)


class TemporaryPasswordRequest(BaseModel):
    temporary_password: str = Field(min_length=12, max_length=256)


def member_payload(profile: UserProfile, application: MembershipApplication) -> dict:
    return {
        "id": str(profile.id),
        "email": profile.email,
        "first_name": profile.first_name,
        "middle_name": profile.middle_name,
        "last_name": profile.last_name,
        "full_name": profile.full_name,
        "phone": profile.phone,
        "role": profile.role,
        "account_status": profile.account_status,
        "student_id": application.student_id,
        "faculty": application.faculty,
        "academic_year": application.academic_year,
        "joined_at": application.reviewed_at or application.submitted_at,
    }


@router.get("")
async def list_members(
    status_filter: str = "all",
    _admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    if status_filter not in {"all", "active", "deactivated"}:
        raise HTTPException(status_code=422, detail="Invalid member status filter")
    query = (
        select(UserProfile, MembershipApplication)
        .join(MembershipApplication, MembershipApplication.applicant_id == UserProfile.id)
        .where(MembershipApplication.status == "approved", UserProfile.role.is_not(None))
        .order_by(UserProfile.full_name.asc())
    )
    if status_filter != "all":
        query = query.where(UserProfile.account_status == status_filter)
    rows = await db.execute(query)
    return [member_payload(profile, application) for profile, application in rows.all()]


@router.patch("/{member_id}")
async def update_member(
    member_id: UUID,
    payload: MemberUpdate,
    admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    profile = await db.get(UserProfile, member_id)
    if profile is None or profile.role is None:
        raise HTTPException(status_code=404, detail="Beacon member not found")
    application = await db.scalar(
        select(MembershipApplication)
        .where(MembershipApplication.applicant_id == member_id, MembershipApplication.status == "approved")
        .order_by(MembershipApplication.reviewed_at.desc().nullslast())
    )
    if application is None:
        raise HTTPException(status_code=404, detail="Approved membership record not found")

    profile.first_name = payload.first_name.strip()
    profile.middle_name = payload.middle_name.strip() or None if payload.middle_name else None
    profile.last_name = payload.last_name.strip()
    profile.full_name = " ".join(part for part in [profile.first_name, profile.middle_name, profile.last_name] if part)
    profile.name_with_initials = profile.name_with_initials
    profile.phone = payload.phone.strip()
    application.student_id = payload.student_id.strip()
    application.faculty = payload.faculty.strip()
    application.academic_year = payload.academic_year.strip()
    db.add(AdminAuditLog(
        admin_id=admin.id, actor_label=admin.full_name, action="member.profile.updated",
        target_type="member", target_id=str(member_id),
        details={"student_id": application.student_id},
    ))
    await db.commit()
    await db.refresh(profile)
    await db.refresh(application)
    return member_payload(profile, application)


@router.patch("/{member_id}/status")
async def update_member_status(
    member_id: UUID,
    payload: MemberStatusUpdate,
    admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    if payload.account_status not in {"active", "deactivated"}:
        raise HTTPException(status_code=422, detail="Status must be active or deactivated")
    profile = await db.get(UserProfile, member_id)
    if profile is None or profile.role is None:
        raise HTTPException(status_code=404, detail="Beacon member not found")
    if profile.account_status == payload.account_status:
        return {"id": str(profile.id), "account_status": profile.account_status}
    old_status = profile.account_status
    profile.account_status = payload.account_status
    db.add(AdminAuditLog(
        admin_id=admin.id, actor_label=admin.full_name,
        action="member.deactivated" if payload.account_status == "deactivated" else "member.reactivated",
        target_type="member", target_id=str(member_id),
        details={"previous_status": old_status, "new_status": payload.account_status},
    ))
    await db.commit()
    return {"id": str(profile.id), "account_status": profile.account_status}



@router.post("/{member_id}/password-reset")
async def send_member_password_reset(
    member_id: UUID,
    _admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    profile = await db.get(UserProfile, member_id)
    if profile is None or profile.role is None:
        raise HTTPException(status_code=404, detail="Beacon member not found")
    if not settings.SUPABASE_URL or not settings.SUPABASE_ANON_KEY:
        raise HTTPException(status_code=503, detail="Password recovery is not configured")
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/recover",
                headers={"apikey": settings.SUPABASE_ANON_KEY, "Content-Type": "application/json"},
                json={"email": profile.email},
            )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Password recovery service unavailable") from exc
    if response.status_code not in {200, 201, 204}:
        raise HTTPException(status_code=502, detail="Unable to send password recovery email")
    db.add(AdminAuditLog(
        admin_id=_admin.id, actor_label=_admin.full_name,
        action="member.password_reset_requested", target_type="member",
        target_id=str(member_id), details={"email": profile.email},
    ))
    await db.commit()
    return {"message": "Password recovery email requested."}


@router.post("/{member_id}/password")
async def set_member_temporary_password(
    member_id: UUID,
    payload: TemporaryPasswordRequest,
    admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    profile = await db.get(UserProfile, member_id)
    if profile is None or profile.role is None:
        raise HTTPException(status_code=404, detail="Beacon member not found")
    if profile.account_status != "active":
        raise HTTPException(status_code=409, detail="Reactivate this member before changing their password")
    if not settings.SUPABASE_URL or not settings.SUPABASE_SERVICE_ROLE_KEY:
        raise HTTPException(status_code=503, detail="Supabase admin password service is not configured")
    if not smtp_is_configured():
        raise HTTPException(status_code=503, detail="Gmail SMTP is not configured")

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.put(
                f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/admin/users/{member_id}",
                headers={
                    "apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
                    "Authorization": f"Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}",
                    "Content-Type": "application/json",
                },
                json={"password": payload.temporary_password},
            )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Supabase password service unavailable") from exc

    if response.status_code != 200:
        raise HTTPException(status_code=502, detail="Supabase could not update the member password")

    profile.must_change_password = True
    await db.commit()
    try:
        await send_email(
            profile.email,
            "Your Colombo Beacon temporary password",
            (
                f"Hello {profile.first_name},\n\n"
                "An administrator has set a temporary password for your Colombo Beacon account.\n\n"
                f"Temporary password: {payload.temporary_password}\n\n"
                "Sign in using this password. You will be required to choose a new password before accessing your workspace. "
                "Do not share this email. If you did not expect this change, contact the Colombo Beacon administrators."
            ),
            (
                f"<p>Hello {profile.first_name},</p>"
                "<p>An administrator has set a temporary password for your Colombo Beacon account.</p>"
                f"<p><strong>Temporary password:</strong> <code>{escape(payload.temporary_password)}</code></p>"
                "<p>Sign in using this password. You must choose a new password before accessing your workspace.</p>"
                "<p>Do not share this email. If you did not expect this change, contact the Colombo Beacon administrators.</p>"
            ),
        )
    except (OSError, RuntimeError, httpx.HTTPError) as exc:
        raise HTTPException(
            status_code=502,
            detail="The password was updated, but the email could not be sent. Contact the member securely before they sign in.",
        ) from exc

    db.add(AdminAuditLog(
        admin_id=admin.id, actor_label=admin.full_name,
        action="member.temporary_password_set", target_type="member",
        target_id=str(member_id), details={"email": profile.email},
    ))
    await db.commit()
    return {"message": f"Temporary password emailed to {profile.email}. The member must change it at next login."}


@router.post("/email/test")
async def send_test_email(
    payload: EmailTestRequest,
    admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    if not smtp_is_configured():
        raise HTTPException(status_code=503, detail="Gmail SMTP is not configured on the backend")
    recipient = payload.recipient.strip()
    if "@" not in recipient or recipient.startswith("@") or recipient.endswith("@"):
        raise HTTPException(status_code=422, detail="Enter a valid recipient email address")
    try:
        await send_email(
            recipient,
            "Colombo Beacon — SMTP test",
            "This is a test email from Colombo Beacon. Gmail SMTP is configured and the backend can send email.",
            "<p>This is a test email from <strong>Colombo Beacon</strong>.</p><p>Gmail SMTP is configured and the backend can send email.</p>",
        )
    except (OSError, RuntimeError, httpx.HTTPError) as exc:
        raise HTTPException(status_code=502, detail="Unable to send the test email. Check the backend SMTP settings and Gmail App Password.") from exc
    db.add(AdminAuditLog(
        admin_id=admin.id, actor_label=admin.full_name,
        action="system.smtp_test_email_sent", target_type="email",
        target_id=recipient, details={"provider": "gmail_smtp"},
    ))
    await db.commit()
    return {"message": f"Test email sent to {recipient}."}
