from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_function
from app.core.database import get_db
from app.models.admin import Admin, AdminAuditLog
from app.models.sports import FacultyStanding
from app.models.live_score import LiveScoreSession
from app.models.user_profile import UserProfile
from app.schemas.live_score import LiveScoreActivate, LiveScoreAdjust, LiveScoreRead, LiveScoreSet

router = APIRouter()


def audit(actor: Admin | UserProfile, action: str, row: LiveScoreSession, details: dict):
    is_admin = isinstance(actor, Admin)
    return AdminAuditLog(
        admin_id=actor.id if is_admin else None,
        member_actor_id=None if is_admin else actor.id,
        actor_label=actor.full_name if is_admin else f"{actor.full_name} ({actor.email})",
        action=action, target_type="live_score_session", target_id=str(row.id), details=details,
    )


@router.get("/active", response_model=LiveScoreRead | None)
async def public_active_live_score(db: AsyncSession = Depends(get_db)):
    return await db.scalar(
        select(LiveScoreSession).where(LiveScoreSession.is_active.is_(True))
        .order_by(LiveScoreSession.updated_at.desc()).limit(1)
    )


@router.get("/admin/access")
async def live_score_access(
    _actor: UserProfile | Admin = Depends(require_function("live_score_management")),
):
    return {"allowed": True}


@router.post("/admin/activate", response_model=LiveScoreRead, status_code=status.HTTP_201_CREATED)
async def activate_live_score(
    payload: LiveScoreActivate,
    actor: UserProfile | Admin = Depends(require_function("live_score_management")),
    db: AsyncSession = Depends(get_db),
):
    if payload.faculty_a_id == payload.faculty_b_id:
        raise HTTPException(status_code=422, detail="Choose two different faculties")
    standings = await db.scalars(
        select(FacultyStanding).where(FacultyStanding.id.in_([payload.faculty_a_id, payload.faculty_b_id]))
    )
    by_id = {row.id: row for row in standings.all()}
    if len(by_id) != 2:
        raise HTTPException(status_code=404, detail="One or both faculties were not found")

    active = await db.scalar(
        select(LiveScoreSession).where(LiveScoreSession.is_active.is_(True)).with_for_update()
    )
    if active:
        active.is_active = False

    row = LiveScoreSession(
        sport=payload.sport.strip(), stage=payload.stage,
        faculty_a_id=payload.faculty_a_id, faculty_b_id=payload.faculty_b_id,
        faculty_a_name=by_id[payload.faculty_a_id].faculty_name,
        faculty_b_name=by_id[payload.faculty_b_id].faculty_name,
        # Scores are VARCHAR to support sport-specific formats such as "142/4".
        score_a="0", score_b="0", venue=payload.venue.strip(), is_active=True,
        updated_by=actor.id,
    )
    db.add(row)
    await db.flush()
    db.add(audit(actor, "live_score.activated", row, {"sport": row.sport, "stage": row.stage}))
    await db.commit()
    await db.refresh(row)
    return row


@router.patch("/admin/{session_id}/adjust", response_model=LiveScoreRead)
async def adjust_live_score(
    session_id: UUID, payload: LiveScoreAdjust,
    actor: UserProfile | Admin = Depends(require_function("live_score_management")),
    db: AsyncSession = Depends(get_db),
):
    row = await db.scalar(select(LiveScoreSession).where(
        LiveScoreSession.id == session_id, LiveScoreSession.is_active.is_(True)
    ).with_for_update())
    if row is None:
        raise HTTPException(status_code=404, detail="No active live score session found")
    field = "score_a" if payload.side == "a" else "score_b"
    current_value = getattr(row, field)
    if not current_value.isdigit():
        raise HTTPException(status_code=422, detail="Tap scoring requires a whole-number score. Use manual entry for this sport format.")
    next_value = int(current_value) + payload.delta
    if next_value < 0 or next_value > 999:
        raise HTTPException(status_code=422, detail="Score must be between 0 and 999")
    setattr(row, field, str(next_value))
    row.updated_by = actor.id
    db.add(audit(actor, "live_score.adjusted", row, {"side": payload.side, "delta": payload.delta}))
    await db.commit()
    await db.refresh(row)
    return row


@router.put("/admin/{session_id}/score", response_model=LiveScoreRead)
async def set_live_score(
    session_id: UUID, payload: LiveScoreSet,
    actor: UserProfile | Admin = Depends(require_function("live_score_management")),
    db: AsyncSession = Depends(get_db),
):
    row = await db.scalar(select(LiveScoreSession).where(
        LiveScoreSession.id == session_id, LiveScoreSession.is_active.is_(True)
    ).with_for_update())
    if row is None:
        raise HTTPException(status_code=404, detail="No active live score session found")
    row.score_a, row.score_b, row.updated_by = payload.score_a, payload.score_b, actor.id
    db.add(audit(actor, "live_score.manually_set", row, payload.model_dump()))
    await db.commit()
    await db.refresh(row)
    return row


@router.post("/admin/{session_id}/deactivate", response_model=LiveScoreRead)
async def deactivate_live_score(
    session_id: UUID,
    actor: UserProfile | Admin = Depends(require_function("live_score_management")),
    db: AsyncSession = Depends(get_db),
):
    row = await db.scalar(select(LiveScoreSession).where(
        LiveScoreSession.id == session_id, LiveScoreSession.is_active.is_(True)
    ).with_for_update())
    if row is None:
        raise HTTPException(status_code=404, detail="No active live score session found")
    row.is_active = False
    row.updated_by = actor.id
    db.add(audit(actor, "live_score.deactivated", row, {}))
    await db.commit()
    await db.refresh(row)
    return row
