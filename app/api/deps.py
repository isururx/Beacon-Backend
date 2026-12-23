from typing import Any
from uuid import UUID

import httpx
import jwt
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


def decode_admin_token(token: str) -> dict[str, Any] | None:
    if not settings.ADMIN_JWT_SECRET:
        return None
    try:
        payload = jwt.decode(token, settings.ADMIN_JWT_SECRET, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    if payload.get("token_type") != "admin" or not payload.get("sub"):
        return None
    return payload


async def get_current_admin(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> Admin:
    if credentials is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    claims = decode_admin_token(credentials.credentials)
    if claims is None:
        raise HTTPException(status_code=401, detail="Invalid or expired administrator session")
    try:
        admin_id = UUID(claims["sub"])
    except (ValueError, TypeError):
        raise HTTPException(status_code=401, detail="Invalid administrator session")
    admin = await db.get(Admin, admin_id)
    if admin is None or not admin.is_active:
        raise HTTPException(status_code=401, detail="Administrator account is inactive")
    return admin


async def get_current_auth_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict[str, Any]:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    if decode_admin_token(credentials.credentials) is not None:
        raise HTTPException(status_code=403, detail="This endpoint is for member accounts")
    if not settings.SUPABASE_URL or not settings.SUPABASE_ANON_KEY:
        raise HTTPException(status_code=503, detail="Authentication is not configured")
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/user",
                headers={"apikey": settings.SUPABASE_ANON_KEY, "Authorization": f"Bearer {credentials.credentials}"},
            )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Authentication service unavailable") from exc
    if response.status_code != 200:
        raise HTTPException(status_code=401, detail="Invalid or expired access token")
    user = response.json()
    if not user.get("email") or not user.get("id") or not user.get("email_confirmed_at"):
        raise HTTPException(status_code=403, detail="Please verify your email before continuing")
    return user


async def get_current_profile(
    auth_user: dict[str, Any] = Depends(get_current_auth_user),
    db: AsyncSession = Depends(get_db),
) -> UserProfile:
    profile = await db.get(UserProfile, UUID(auth_user["id"]))
    if profile is None or profile.account_status != "active":
        raise HTTPException(status_code=403, detail="An active Beacon profile is required")
    if profile.must_change_password:
        raise HTTPException(status_code=403, detail="You must change your temporary password before continuing")
    return profile


async def require_admin(admin: Admin = Depends(get_current_admin)) -> Admin:
    return admin


def require_function(function_key: str):
    async def dependency(
        credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
        db: AsyncSession = Depends(get_db),
    ) -> UserProfile | Admin:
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
            return admin

        user = await get_current_auth_user(credentials)
        profile = await db.get(UserProfile, UUID(user["id"]))
        if profile is None or profile.account_status != "active":
            raise HTTPException(status_code=403, detail="An active Beacon profile is required")
        if profile.must_change_password:
            raise HTTPException(status_code=403, detail="You must change your temporary password before continuing")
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
