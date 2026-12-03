from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_auth_user, get_current_profile
from app.core.database import get_db
from app.models.membership_application import MembershipApplication
from app.models.user_profile import UserProfile
from app.schemas.membership import MembershipApplicationCreate, MembershipApplicationRead, MembershipApplicationStatus

router = APIRouter()




@router.get("/me")
async def get_my_profile(
    profile: UserProfile = Depends(get_current_profile),
):
    """Return the authenticated user's Beacon profile and portal access flags."""
    return {
        "id": str(profile.id),
        "email": profile.email,
        "full_name": profile.full_name,
        "role": profile.role,
        "is_admin": profile.is_admin,
    }


@router.post("/applications/me", response_model=MembershipApplicationRead, status_code=status.HTTP_201_CREATED)
async def submit_my_application(
    payload: MembershipApplicationCreate,
    auth_user: dict = Depends(get_current_auth_user),
    db: AsyncSession = Depends(get_db),
):
    auth_user_id = UUID(auth_user["id"])
    email = auth_user["email"].strip().lower()

    latest = await db.scalar(
        select(MembershipApplication)
        .where(MembershipApplication.applicant_id == auth_user_id)
        .order_by(desc(MembershipApplication.submitted_at))
        .limit(1)
    )
    if latest and latest.status in {"pending", "approved"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You already have an active or approved membership application.",
        )

    profile = await db.get(UserProfile, auth_user_id)
    full_name = " ".join(
        part for part in [payload.first_name, payload.middle_name, payload.last_name] if part
    )
    if profile is None:
        profile = UserProfile(
            id=auth_user_id,
            email=email,
            name_with_initials=payload.name_with_initials,
            first_name=payload.first_name,
            middle_name=payload.middle_name,
            last_name=payload.last_name,
            full_name=full_name,
            phone=payload.phone,
            role=None,
            account_status="active",
        )
        db.add(profile)
        # Ensure the referenced user profile exists before inserting the application.
        await db.flush()
    else:
        profile.name_with_initials = payload.name_with_initials
        profile.first_name = payload.first_name
        profile.middle_name = payload.middle_name
        profile.last_name = payload.last_name
        profile.full_name = full_name
        profile.phone = payload.phone

    application = MembershipApplication(
        applicant_id=auth_user_id,
        student_id=payload.student_id,
        faculty=payload.faculty,
        academic_year=payload.academic_year,
        motivation=payload.motivation,
        status="pending",
    )
    db.add(application)
    await db.commit()
    await db.refresh(application)
    return application


@router.get("/applications/me", response_model=MembershipApplicationStatus)
async def get_my_application(
    auth_user: dict = Depends(get_current_auth_user),
    db: AsyncSession = Depends(get_db),
):
    auth_user_id = UUID(auth_user["id"])
    application = await db.scalar(
        select(MembershipApplication)
        .where(MembershipApplication.applicant_id == auth_user_id)
        .order_by(desc(MembershipApplication.submitted_at))
        .limit(1)
    )
    if application is None:
        raise HTTPException(status_code=404, detail="No membership application found")

    profile = await db.get(UserProfile, auth_user_id)
    return MembershipApplicationStatus(
        application=application,
        member_role=profile.role if profile else None,
    )
