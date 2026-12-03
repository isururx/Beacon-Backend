from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin, require_function
from app.core.database import get_db
from app.models.membership_application import MembershipApplication
from app.models.system_function import FunctionAssignment, SystemFunction
from app.models.user_profile import UserProfile
from app.schemas.admin import (
    ApplicantSummary, ApplicationDecision, FunctionAssignmentCreate,
    FunctionAssignmentRead, FunctionRead,
)

router = APIRouter()




@router.get("/members")
async def list_members(
    _admin: UserProfile = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.scalars(
        select(UserProfile)
        .where(UserProfile.role.is_not(None), UserProfile.account_status == "active")
        .order_by(UserProfile.full_name.asc())
    )
    return [
        {"id": member.id, "full_name": member.full_name, "email": member.email, "role": member.role}
        for member in result.all()
    ]

@router.get("/functions", response_model=list[FunctionRead])
async def list_functions(
    _admin: UserProfile = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.scalars(select(SystemFunction).order_by(SystemFunction.name))
    return list(result.all())


@router.get("/functions/{function_key}/assignments", response_model=list[FunctionAssignmentRead])
async def list_function_assignments(
    function_key: str,
    _admin: UserProfile = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    function = await db.scalar(select(SystemFunction).where(SystemFunction.key == function_key))
    if function is None:
        raise HTTPException(status_code=404, detail="Function not found")
    result = await db.scalars(
        select(FunctionAssignment).where(FunctionAssignment.function_id == function.id)
        .order_by(FunctionAssignment.created_at)
    )
    return list(result.all())


@router.post(
    "/functions/{function_key}/assignments",
    response_model=FunctionAssignmentRead,
    status_code=status.HTTP_201_CREATED,
)
async def assign_function(
    function_key: str,
    payload: FunctionAssignmentCreate,
    admin: UserProfile = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    function = await db.scalar(
        select(SystemFunction).where(SystemFunction.key == function_key, SystemFunction.is_active.is_(True))
    )
    if function is None:
        raise HTTPException(status_code=404, detail="Active function not found")
    member = await db.get(UserProfile, payload.member_id)
    if member is None or member.account_status != "active" or member.role is None:
        raise HTTPException(status_code=404, detail="Active Beacon member not found")
    existing = await db.scalar(
        select(FunctionAssignment).where(
            FunctionAssignment.function_id == function.id,
            FunctionAssignment.member_id == member.id,
        )
    )
    if existing:
        return existing
    assignment = FunctionAssignment(
        function_id=function.id, member_id=member.id, assigned_by=admin.id
    )
    db.add(assignment)
    await db.commit()
    await db.refresh(assignment)
    return assignment


@router.delete("/functions/{function_key}/assignments/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_function_assignment(
    function_key: str,
    member_id: UUID,
    _admin: UserProfile = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    function = await db.scalar(select(SystemFunction).where(SystemFunction.key == function_key))
    if function is None:
        raise HTTPException(status_code=404, detail="Function not found")
    assignment = await db.scalar(
        select(FunctionAssignment).where(
            FunctionAssignment.function_id == function.id,
            FunctionAssignment.member_id == member_id,
        )
    )
    if assignment is None:
        raise HTTPException(status_code=404, detail="Function assignment not found")
    await db.delete(assignment)
    await db.commit()


@router.get("/membership-applications", response_model=list[ApplicantSummary])
async def list_membership_applications(
    status_filter: str = "pending",
    _reviewer: UserProfile = Depends(require_function("membership_application_review")),
    db: AsyncSession = Depends(get_db),
):
    allowed = {"pending", "approved", "rejected", "withdrawn"}
    if status_filter not in allowed:
        raise HTTPException(status_code=422, detail="Invalid application status filter")
    rows = await db.execute(
        select(MembershipApplication, UserProfile)
        .join(UserProfile, UserProfile.id == MembershipApplication.applicant_id)
        .where(MembershipApplication.status == status_filter)
        .order_by(MembershipApplication.submitted_at.asc())
    )
    return [
        ApplicantSummary(
            id=application.id,
            email=profile.email,
            name_with_initials=profile.name_with_initials,
            first_name=profile.first_name,
            middle_name=profile.middle_name,
            last_name=profile.last_name,
            phone=profile.phone,
            student_id=application.student_id,
            faculty=application.faculty,
            academic_year=application.academic_year,
            motivation=application.motivation,
            status=application.status,
            submitted_at=application.submitted_at,
        )
        for application, profile in rows.all()
    ]


@router.post("/membership-applications/{application_id}/approve", response_model=ApplicantSummary)
async def approve_membership_application(
    application_id: UUID,
    reviewer: UserProfile = Depends(require_function("membership_application_review")),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        update(MembershipApplication)
        .where(MembershipApplication.id == application_id, MembershipApplication.status == "pending")
        .values(status="approved", reviewed_by=reviewer.id, reviewed_at=datetime.now(timezone.utc))
        .returning(MembershipApplication.applicant_id)
    )
    applicant_id = result.scalar_one_or_none()
    if applicant_id is None:
        await db.rollback()
        raise HTTPException(status_code=409, detail="This application is no longer pending")
    profile = await db.get(UserProfile, applicant_id)
    if profile is None:
        await db.rollback()
        raise HTTPException(status_code=404, detail="Applicant profile not found")
    profile.role = "Club Member"
    application = await db.get(MembershipApplication, application_id)
    await db.commit()
    return ApplicantSummary(
        id=application.id, email=profile.email, name_with_initials=profile.name_with_initials,
        first_name=profile.first_name, middle_name=profile.middle_name, last_name=profile.last_name,
        phone=profile.phone, student_id=application.student_id, faculty=application.faculty,
        academic_year=application.academic_year, motivation=application.motivation,
        status=application.status, submitted_at=application.submitted_at,
    )


@router.post("/membership-applications/{application_id}/reject", response_model=ApplicantSummary)
async def reject_membership_application(
    application_id: UUID,
    payload: ApplicationDecision,
    reviewer: UserProfile = Depends(require_function("membership_application_review")),
    db: AsyncSession = Depends(get_db),
):
    reason = (payload.rejection_reason or "").strip()
    if not reason:
        raise HTTPException(status_code=422, detail="A rejection reason is required")
    result = await db.execute(
        update(MembershipApplication)
        .where(MembershipApplication.id == application_id, MembershipApplication.status == "pending")
        .values(
            status="rejected", review_note=reason,
            reviewed_by=reviewer.id, reviewed_at=datetime.now(timezone.utc),
        )
        .returning(MembershipApplication.applicant_id)
    )
    applicant_id = result.scalar_one_or_none()
    if applicant_id is None:
        await db.rollback()
        raise HTTPException(status_code=409, detail="This application is no longer pending")
    profile = await db.get(UserProfile, applicant_id)
    application = await db.get(MembershipApplication, application_id)
    await db.commit()
    return ApplicantSummary(
        id=application.id, email=profile.email, name_with_initials=profile.name_with_initials,
        first_name=profile.first_name, middle_name=profile.middle_name, last_name=profile.last_name,
        phone=profile.phone, student_id=application.student_id, faculty=application.faculty,
        academic_year=application.academic_year, motivation=application.motivation,
        status=application.status, submitted_at=application.submitted_at,
    )
