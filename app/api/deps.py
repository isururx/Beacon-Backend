from typing import Any
from uuid import UUID

import httpx
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.models.admin import Admin
from app.models.system_function import FunctionAssignment, SystemFunction
from app.models.user_profile import UserProfile

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_auth_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict[str, Any]:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    if not settings.SUPABASE_URL or not settings.SUPABASE_ANON_KEY:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Authentication is not configured")
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/user",
                headers={"apikey": settings.SUPABASE_ANON_KEY, "Authorization": f"Bearer {credentials.credentials}"},
            )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Authentication service unavailable") from exc
    if response.status_code != 200:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired access token")
    user = response.json()
    if not user.get("email") or not user.get("id") or not user.get("email_confirmed_at"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Please verify your email before continuing")
    return user


async def get_current_profile(
    auth_user: dict[str, Any] = Depends(get_current_auth_user),
    db: AsyncSession = Depends(get_db),
) -> UserProfile:
    profile = await db.get(UserProfile, UUID(auth_user["id"]))
    if profile is None or profile.account_status != "active":
        raise HTTPException(status_code=403, detail="An active Beacon profile is required")
    return profile


async def is_system_admin(profile_id: UUID, db: AsyncSession) -> bool:
    return await db.scalar(select(Admin.user_id).where(Admin.user_id == profile_id).limit(1)) is not None


async def require_admin(
    profile: UserProfile = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
) -> UserProfile:
    if not await is_system_admin(profile.id, db):
        raise HTTPException(status_code=403, detail="Administrator access required")
    return profile


def require_function(function_key: str):
    async def dependency(
        profile: UserProfile = Depends(get_current_profile),
        db: AsyncSession = Depends(get_db),
    ) -> UserProfile:
        # System administrators bypass function assignments; ordinary members do not.
        if await is_system_admin(profile.id, db):
            return profile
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
        if assignment is None:
            raise HTTPException(status_code=403, detail="You are not assigned to this function")
        return profile
    return dependency
