from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import bearer_scheme, decode_admin_token, get_current_auth_user, require_admin, require_function
from app.core.database import get_db
from app.models.admin import Admin, AdminAuditLog
from app.models.membership_application import MembershipApplication
from app.models.system_function import FunctionAssignment, SystemFunction
from app.models.user_profile import UserProfile
from app.schemas.admin import (
    ApplicantSummary, ApplicationDecision, FunctionAssignmentCreate,
    FunctionAssignmentRead, FunctionRead,
)

router = APIRouter()



def record_admin_action(
    db: AsyncSession,
    actor: Admin | UserProfile,
    action: str,
    target_type: str,
    target_id: UUID | str | None = None,
    details: dict | None = None,
) -> None:
    """Write an audit event in the same transaction as the operation."""
    is_admin_actor = isinstance(actor, Admin)
    db.add(AdminAuditLog(
        admin_id=actor.id if is_admin_actor else None,
        member_actor_id=None if is_admin_actor else actor.id,
        actor_label=actor.full_name if is_admin_actor else f"{actor.full_name} ({actor.email})",
        action=action,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        details=details or {},
    ))


@router.get("/audit-logs")
async def list_admin_audit_logs(
    limit: int = 100,
    offset: int = 0,
    _admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    if limit < 1 or limit > 500 or offset < 0:
        raise HTTPException(status_code=422, detail="Invalid pagination")
    rows = await db.execute(
        select(AdminAuditLog, Admin, UserProfile)
        .outerjoin(Admin, Admin.id == AdminAuditLog.admin_id)
        .outerjoin(UserProfile, UserProfile.id == AdminAuditLog.member_actor_id)
        .order_by(AdminAuditLog.created_at.desc())
        .offset(offset)
        .limit(limit)
    )
    return [
        {
            "id": log.id,
            "actor_name": admin.full_name if admin else (member.full_name if member else log.actor_label),
            "actor_email": admin.email if admin else (member.email if member else None),
            "actor_type": "admin" if admin else "member_reviewer",
            "action": log.action,
            "target_type": log.target_type,
            "target_id": log.target_id,
            "details": log.details,
            "ip_address": log.ip_address,
            "user_agent": log.user_agent,
            "created_at": log.created_at,
        }
        for log, admin, member in rows.all()
    ]

@router.get("/members")
async def list_members(
    _admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(UserProfile, MembershipApplication.student_id)
        .join(MembershipApplication, MembershipApplication.applicant_id == UserProfile.id)
        .where(
            UserProfile.role.is_not(None),
            UserProfile.account_status == "active",
            MembershipApplication.status == "approved",
        )
        .order_by(UserProfile.full_name.asc())
    )
    return [
        {
            "id": member.id,
            "full_name": member.full_name,
            "email": member.email,
            "role": member.role,
            "student_id": student_id,
        }
        for member, student_id in result.all()
    ]

@router.get("/functions", response_model=list[FunctionRead])
async def list_functions(
    _admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.scalars(select(SystemFunction).order_by(SystemFunction.name))
    return list(result.all())


@router.get("/functions/{function_key}/assignments", response_model=list[FunctionAssignmentRead])
async def list_function_assignments(
    function_key: str,
    _admin: Admin = Depends(require_admin),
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
    admin: Admin = Depends(require_admin),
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
        function_id=function.id, member_id=member.id, assigned_by=None, assigned_by_admin_id=admin.id
    )
    db.add(assignment)
    await db.flush()
    record_admin_action(db, admin, "function.assignment.created", "function_assignment", assignment.id, {"function_key": function_key, "member_id": str(member.id)})
    await db.commit()
    await db.refresh(assignment)
    return assignment


@router.delete("/functions/{function_key}/assignments/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_function_assignment(
    function_key: str,
    member_id: UUID,
    _admin: Admin = Depends(require_admin),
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
    record_admin_action(db, _admin, "function.assignment.removed", "function_assignment", assignment.id, {"function_key": function_key, "member_id": str(member_id)})
    await db.delete(assignment)
    await db.commit()


@router.get("/functions/access")
async def get_member_function_accesses(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
):
    """Return all active feature assignments in one authenticated request."""
    if credentials is None:
        raise HTTPException(status_code=401, detail="Authentication required")

    claims = decode_admin_token(credentials.credentials)
    if claims is not None:
        try:
            admin = await db.get(Admin, UUID(claims["sub"]))
        except (ValueError, TypeError):
            admin = None
        if admin is None or not admin.is_active:
            raise HTTPException(status_code=401, detail="Administrator account is inactive")
        keys = await db.scalars(select(SystemFunction.key).where(SystemFunction.is_active.is_(True)))
        return {"allowed_functions": list(keys.all())}

    user = await get_current_auth_user(credentials)
    profile = await db.get(UserProfile, UUID(user["id"]))
    if profile is None or profile.account_status != "active":
        raise HTTPException(status_code=403, detail="An active Beacon profile is required")
    if profile.must_change_password:
        raise HTTPException(status_code=403, detail="You must change your temporary password before continuing")

    keys = await db.scalars(
        select(SystemFunction.key)
        .join(FunctionAssignment, FunctionAssignment.function_id == SystemFunction.id)
        .where(
            FunctionAssignment.member_id == profile.id,
            SystemFunction.is_active.is_(True),
        )
    )
    return {"allowed_functions": list(keys.all())}


@router.get("/functions/{function_key}/access")
async def get_member_function_access(
    function_key: str,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
):
    """Return feature access without raising 403 for an unassigned member."""
    if credentials is None:
        raise HTTPException(status_code=401, detail="Authentication required")

    claims = decode_admin_token(credentials.credentials)
    if claims is not None:
        try:
            admin = await db.get(Admin, UUID(claims["sub"]))
        except (ValueError, TypeError):
            admin = None
        if admin is None or not admin.is_active:
            raise HTTPException(status_code=401, detail="Administrator account is inactive")
        return {"allowed": True}

    user = await get_current_auth_user(credentials)
    profile = await db.get(UserProfile, UUID(user["id"]))
    if profile is None or profile.account_status != "active":
        raise HTTPException(status_code=403, detail="An active Beacon profile is required")

    assignment = await db.scalar(
        select(FunctionAssignment.id)
        .join(SystemFunction, SystemFunction.id == FunctionAssignment.function_id)
        .where(
            FunctionAssignment.member_id == profile.id,
            SystemFunction.key == function_key,
            SystemFunction.is_active.is_(True),
        )
        .limit(1)
    )
    return {"allowed": assignment is not None}


@router.get("/membership-applications", response_model=list[ApplicantSummary])
async def list_membership_applications(
    status_filter: str = "pending",
    _reviewer: UserProfile | Admin = Depends(require_function("membership_application_review")),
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
    reviewer: UserProfile | Admin = Depends(require_function("membership_application_review")),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        update(MembershipApplication)
        .where(MembershipApplication.id == application_id, MembershipApplication.status == "pending")
        .values(status="approved", reviewed_by=reviewer.id if isinstance(reviewer, UserProfile) else None, reviewed_by_admin_id=reviewer.id if isinstance(reviewer, Admin) else None, reviewed_at=datetime.now(timezone.utc))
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
    record_admin_action(db, reviewer, "membership.application.approved", "membership_application", application_id, {"applicant_id": str(applicant_id), "new_member_role": "Club Member"})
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
    reviewer: UserProfile | Admin = Depends(require_function("membership_application_review")),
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
            reviewed_by=reviewer.id if isinstance(reviewer, UserProfile) else None,
            reviewed_by_admin_id=reviewer.id if isinstance(reviewer, Admin) else None, reviewed_at=datetime.now(timezone.utc),
        )
        .returning(MembershipApplication.applicant_id)
    )
    applicant_id = result.scalar_one_or_none()
    if applicant_id is None:
        await db.rollback()
        raise HTTPException(status_code=409, detail="This application is no longer pending")
    profile = await db.get(UserProfile, applicant_id)
    application = await db.get(MembershipApplication, application_id)
    record_admin_action(db, reviewer, "membership.application.rejected", "membership_application", application_id, {"applicant_id": str(applicant_id), "rejection_reason": reason})
    await db.commit()
    return ApplicantSummary(
        id=application.id, email=profile.email, name_with_initials=profile.name_with_initials,
        first_name=profile.first_name, middle_name=profile.middle_name, last_name=profile.last_name,
        phone=profile.phone, student_id=application.student_id, faculty=application.faculty,
        academic_year=application.academic_year, motivation=application.motivation,
        status=application.status, submitted_at=application.submitted_at,
    )
