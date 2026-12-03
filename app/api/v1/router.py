from fastapi import APIRouter

from app.api.v1.routers.admin import router as admin_router
from app.api.v1.routers.auth import router as auth_router
from app.api.v1.routers.health import router as health_router
from app.api.v1.routers.membership import router as membership_router
from app.api.v1.routers.registration import router as registration_router

api_router = APIRouter()

api_router.include_router(health_router, prefix="/health", tags=["health"])
api_router.include_router(auth_router, prefix="/auth", tags=["authentication"])
api_router.include_router(membership_router, prefix="/membership", tags=["membership"])
api_router.include_router(registration_router, prefix="/membership", tags=["registration"])
api_router.include_router(admin_router, prefix="/admin", tags=["admin"])
