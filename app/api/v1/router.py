from fastapi import APIRouter

from app.api.v1.routers.admin import router as admin_router
from app.api.v1.routers.auth import router as auth_router
from app.api.v1.routers.health import router as health_router
from app.api.v1.routers.membership import router as membership_router
from app.api.v1.routers.sports import router as sports_router
from app.api.v1.routers.live_score import router as live_score_router
from app.api.v1.routers.member_management import router as member_management_router
from app.api.v1.routers.articles import router as articles_router

api_router = APIRouter()

api_router.include_router(health_router, prefix="/health", tags=["health"])
api_router.include_router(auth_router, prefix="/auth", tags=["authentication"])
api_router.include_router(membership_router, prefix="/membership", tags=["membership"])
api_router.include_router(admin_router, prefix="/admin", tags=["admin"])
api_router.include_router(sports_router, prefix="/sports", tags=["sports"])
api_router.include_router(live_score_router, prefix="/live-score", tags=["live-score"])
api_router.include_router(member_management_router, prefix="/member-management/members", tags=["member-management"])
api_router.include_router(articles_router, prefix="/articles", tags=["articles"])
