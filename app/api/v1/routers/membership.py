from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_auth_user
from app.core.database import get_db
from app.models.membership_application import MembershipApplication
from app.models.user_profile import UserProfile
from app.schemas.membership import MembershipApplicationCreate, MembershipApplicationRead, MembershipApplicationStatus

router = APIRouter()


@router.post("/applications/me", response_model=MembershipApplicationRead, status_code=status.HTTP_201_CREATED)
async def submit_my_application(
    payload: MembershipApplicationCreate,
    auth_user: dict = Depends(get_current_auth_user),
    db: AsyncSession = Depends(get_db),
):
    auth_user_id = UUID(auth_user["id"])
    email = auth_user["email"].strip().lower()

    existing = await db.scalar(
        select(MembershipApplication).where(MembershipApplication.applicant_id == auth_user_id)
    )
    if existing:
        raise HTTPException(status_code=409, detail="A membership application already exists for this account")

    profile = await db.get(UserProfile, auth_user_id)
    if profile is None:
        profile = UserProfile(
            id=auth_user_id,
            email=email,
            full_name=payload.full_name.strip(),
            phone=payload.phone.strip() if payload.phone else None,
            role=None,
            account_status="active",
        )
        db.add(profile)
    else:
        profile.full_name = payload.full_name.strip()
        profile.phone = payload.phone.strip() if payload.phone else None

    application = MembershipApplication(
        applicant_id=auth_user_id,
        student_id=payload.student_id.strip(),
        faculty=payload.faculty.strip(),
        academic_year=payload.academic_year.strip(),
        motivation=payload.motivation.strip(),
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
        select(MembershipApplication).where(MembershipApplication.applicant_id == auth_user_id)
    )
    if application is None:
        raise HTTPException(status_code=404, detail="No membership application found")

    profile = await db.get(UserProfile, auth_user_id)
    return MembershipApplicationStatus(
        application=application,
        member_role=profile.role if profile else None,
    )
