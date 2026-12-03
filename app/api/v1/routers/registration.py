from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
import httpx

from app.core.config import settings

router = APIRouter()


class ResendConfirmationRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)


@router.post("/registration/resend-confirmation", status_code=status.HTTP_202_ACCEPTED)
async def resend_registration_confirmation(payload: ResendConfirmationRequest):
    """Ask Supabase Auth to resend a signup confirmation without creating another user.

    The response deliberately does not reveal whether an email is registered.
    A 202 means Auth accepted the request; it does not guarantee inbox delivery.
    """
    email = payload.email.strip().lower()
    if "@" not in email or email.startswith("@") or email.endswith("@"):
        raise HTTPException(status_code=422, detail="Enter a valid email address.")

    if not settings.SUPABASE_URL or not settings.SUPABASE_ANON_KEY:
        raise HTTPException(status_code=503, detail="Email confirmation is not configured.")

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/resend",
                headers={
                    "apikey": settings.SUPABASE_ANON_KEY,
                    "Content-Type": "application/json",
                },
                json={
                    "type": "signup",
                    "email": email,
                    "options": {
                        "emailRedirectTo": f"{settings.FRONTEND_URL.rstrip('/')}/register/verify"
                    },
                },
            )
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="Confirmation request timed out. Please try again shortly.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Could not reach the email confirmation service.") from exc

    if response.is_success:
        return {
            "message": "If this address has a pending registration, Supabase accepted a confirmation email request. Check your inbox and spam folder."
        }

    try:
        auth_error = response.json()
    except ValueError:
        auth_error = {}
    auth_message = (
        auth_error.get("msg")
        or auth_error.get("message")
        or auth_error.get("error_description")
        or "The confirmation service rejected the request."
    )
    if response.status_code == 429:
        raise HTTPException(status_code=429, detail="Too many requests. Please wait before trying again.")
    if response.status_code in (400, 422):
        # Keep account existence private while surfacing a useful validation/rate-limit class.
        raise HTTPException(status_code=400, detail="The confirmation request could not be processed. Check the address and try again later.")
    if response.status_code >= 500:
        raise HTTPException(status_code=502, detail="The confirmation service is temporarily unavailable.")
    raise HTTPException(status_code=502, detail=f"Confirmation request failed: {auth_message[:180]}")
