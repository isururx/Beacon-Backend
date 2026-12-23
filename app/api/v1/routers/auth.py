from datetime import datetime, timedelta, timezone
from uuid import UUID

import httpx
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import bearer_scheme, decode_admin_token, get_current_admin
from app.core.config import settings
from app.core.database import get_db
from app.models.admin import Admin
from app.models.user_profile import UserProfile

router = APIRouter()
password_hasher = PasswordHasher()


class LoginRequest(BaseModel):
    identifier: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=256)


def _admin_token(admin: Admin) -> tuple[str, int]:
    if not settings.ADMIN_JWT_SECRET:
        raise HTTPException(status_code=503, detail="Administrator authentication is not configured")
    expires_in = max(5, settings.ADMIN_JWT_EXPIRE_MINUTES) * 60
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": str(admin.id),
            "token_type": "admin",
            "iat": now,
            "exp": now + timedelta(seconds=expires_in),
        },
        settings.ADMIN_JWT_SECRET,
        algorithm="HS256",
    )
    return token, expires_in


@router.post("/login")
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)):
    identifier = payload.identifier.strip()
    admin = await db.scalar(
        select(Admin).where(
            or_(
                func.lower(Admin.username) == identifier.lower(),
                func.lower(Admin.email) == identifier.lower(),
            )
        )
    )
    if admin is not None:
        if not admin.is_active:
            raise HTTPException(status_code=401, detail="Invalid username/email or password")
        try:
            password_hasher.verify(admin.password_hash, payload.password)
        except (VerifyMismatchError, InvalidHashError, VerificationError, TypeError):
            raise HTTPException(status_code=401, detail="Invalid username/email or password")
        if password_hasher.check_needs_rehash(admin.password_hash):
            admin.password_hash = password_hasher.hash(payload.password)
            await db.commit()
        token, expires_in = _admin_token(admin)
        return {
            "account_type": "admin",
            "access_token": token,
            "token_type": "bearer",
            "expires_in": expires_in,
            "admin": {"id": str(admin.id), "username": admin.username, "email": admin.email, "full_name": admin.full_name},
        }

    if not settings.SUPABASE_URL or not settings.SUPABASE_ANON_KEY:
        raise HTTPException(status_code=503, detail="Member authentication is not configured")
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/token?grant_type=password",
                headers={"apikey": settings.SUPABASE_ANON_KEY, "Content-Type": "application/json"},
                json={"email": identifier, "password": payload.password},
            )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Authentication service unavailable") from exc
    if response.status_code != 200:
        try:
            error_payload = response.json()
        except ValueError:
            error_payload = {}
        detail = error_payload.get("msg") or error_payload.get("message") or "Invalid email or password"
        raise HTTPException(status_code=401, detail=detail)
    session = response.json()
    if not session.get("access_token") or not session.get("refresh_token"):
        raise HTTPException(status_code=502, detail="Authentication service returned an incomplete session")
    return {
        "account_type": "member",
        "access_token": session["access_token"],
        "refresh_token": session["refresh_token"],
        "token_type": session.get("token_type", "bearer"),
        "expires_in": session.get("expires_in"),
    }


@router.get("/me")
async def current_identity(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
):
    if credentials is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    claims = decode_admin_token(credentials.credentials)
    if claims is not None:
        admin = await get_current_admin(credentials, db)
        return {
            "account_type": "admin",
            "id": str(admin.id),
            "username": admin.username,
            "email": admin.email,
            "full_name": admin.full_name,
            "role": None,
            "is_admin": True,
        }
    profile = await get_current_profile_from_token(credentials.credentials, db)
    return {
        "account_type": "member",
        "id": str(profile.id),
        "email": profile.email,
        "full_name": profile.full_name,
        "role": profile.role,
        "is_admin": False,
        "must_change_password": profile.must_change_password,
    }


class ChangeOwnPasswordRequest(BaseModel):
    new_password: str = Field(min_length=12, max_length=256)


@router.post("/change-temporary-password")
async def change_temporary_password(
    payload: ChangeOwnPasswordRequest,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
):
    from app.api.deps import get_current_auth_user
    if credentials is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    user = await get_current_auth_user(credentials)
    profile = await db.get(UserProfile, UUID(user["id"]))
    if profile is None or profile.account_status != "active":
        raise HTTPException(status_code=403, detail="An active Beacon profile is required")
    if not profile.must_change_password:
        raise HTTPException(status_code=409, detail="A temporary password change is not pending")
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.put(
                f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/user",
                headers={"apikey": settings.SUPABASE_ANON_KEY, "Authorization": f"Bearer {credentials.credentials}", "Content-Type": "application/json"},
                json={"password": payload.new_password},
            )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Password service unavailable") from exc
    if response.status_code != 200:
        raise HTTPException(status_code=502, detail="Unable to update password. Please try again.")
    profile.must_change_password = False
    await db.commit()
    return {"message": "Password changed successfully."}


async def get_current_profile_from_token(token: str, db: AsyncSession) -> UserProfile:
    from app.api.deps import get_current_auth_user
    from fastapi.security import HTTPAuthorizationCredentials
    user = await get_current_auth_user(HTTPAuthorizationCredentials(scheme="Bearer", credentials=token))
    profile = await db.get(UserProfile, UUID(user["id"]))
    if profile is None or profile.account_status != "active":
        raise HTTPException(status_code=403, detail="An active Beacon profile is required")
    return profile
