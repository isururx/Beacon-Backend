from fastapi import APIRouter
from sqlalchemy import text

from app.core.database import get_db

router = APIRouter()


@router.get("")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "colombo-beacon-api"}


@router.get("/db")
async def database_health() -> dict[str, str]:
    async for session in get_db():
        await session.execute(text("SELECT 1"))

    return {"status": "ok", "database": "connected"}
