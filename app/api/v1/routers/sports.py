from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_function
from app.core.database import get_db
from app.models.admin import Admin, AdminAuditLog
from app.models.sports import FacultyStanding, SportsMatch
from app.models.user_profile import UserProfile
from app.schemas.sports import (
    MatchComplete, MatchCreate, MatchRead,
    StandingRead, StandingUpdate, MatchUpdate,
)

router = APIRouter()


def _audit(actor: Admin | UserProfile, action: str, target_type: str, target_id: UUID | str, details: dict):
    is_admin = isinstance(actor, Admin)
    return AdminAuditLog(
        admin_id=actor.id if is_admin else None,
        member_actor_id=None if is_admin else actor.id,
        actor_label=actor.full_name if is_admin else f"{actor.full_name} ({actor.email})",
        action=action, target_type=target_type, target_id=str(target_id), details=details,
    )


@router.get("/standings", response_model=list[StandingRead])
async def public_standings(db: AsyncSession = Depends(get_db)):
    rows = await db.scalars(select(FacultyStanding).order_by(FacultyStanding.faculty_name))
    return list(rows.all())


@router.get("/matches", response_model=list[MatchRead])
async def public_matches(status_filter: str | None = None, db: AsyncSession = Depends(get_db)):
    if status_filter not in (None, "upcoming", "completed"):
        raise HTTPException(status_code=422, detail="Invalid match status")
    query = select(SportsMatch)
    if status_filter:
        query = query.where(SportsMatch.status == status_filter)
    rows = await db.scalars(query.order_by(SportsMatch.match_date.desc()))
    return list(rows.all())


@router.put("/admin/standings/{standing_id}", response_model=StandingRead)
async def update_standing(
    standing_id: UUID, payload: StandingUpdate,
    actor: UserProfile | Admin = Depends(require_function("sports_content_management")),
    db: AsyncSession = Depends(get_db),
):
    row = await db.get(FacultyStanding, standing_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Faculty standing not found")
    row.men_points = payload.men_points
    row.women_points = payload.women_points
    db.add(_audit(actor, "sports.standing.updated", "faculty_standing", row.id, payload.model_dump()))
    await db.commit()
    await db.refresh(row)
    return row


@router.post("/admin/matches", response_model=MatchRead, status_code=status.HTTP_201_CREATED)
async def create_match(
    payload: MatchCreate,
    actor: UserProfile | Admin = Depends(require_function("sports_content_management")),
    db: AsyncSession = Depends(get_db),
):
    row = SportsMatch(**payload.model_dump(), status="upcoming")
    db.add(row)
    await db.flush()
    db.add(_audit(actor, "sports.match.created", "sports_match", row.id, {"sport": row.sport, "venue": row.venue}))
    await db.commit()
    await db.refresh(row)
    return row


@router.post("/admin/matches/{match_id}/complete", response_model=MatchRead)
async def complete_match(
    match_id: UUID, payload: MatchComplete,
    actor: UserProfile | Admin = Depends(require_function("sports_content_management")),
    db: AsyncSession = Depends(get_db),
):
    row = await db.scalar(select(SportsMatch).where(SportsMatch.id == match_id).with_for_update())
    if row is None:
        raise HTTPException(status_code=404, detail="Match not found")
    if row.status == "completed":
        raise HTTPException(status_code=409, detail="Match is already completed")

    standings = await db.scalars(select(FacultyStanding).with_for_update())
    standing_by_id = {standing.id: standing for standing in standings.all()}
    submitted_ids = [item.faculty_id for item in payload.faculty_points]
    if len(submitted_ids) != len(set(submitted_ids)):
        raise HTTPException(status_code=422, detail="Duplicate faculty points were submitted")
    if set(submitted_ids) != set(standing_by_id):
        raise HTTPException(status_code=422, detail="Submit points for every current standings participant")

    results = []
    for item in payload.faculty_points:
        standing = standing_by_id[item.faculty_id]
        standing.men_points += item.men_points
        standing.women_points += item.women_points
        results.append({
            "faculty_id": str(standing.id),
            "faculty_name": standing.faculty_name,
            "men_points": item.men_points,
            "women_points": item.women_points,
        })

    row.faculty_points = results
    row.status = "completed"
    row.notes = payload.notes if payload.notes is not None else row.notes
    db.add(_audit(actor, "sports.match.completed", "sports_match", row.id, {"faculty_points": results}))
    await db.commit()
    await db.refresh(row)
    return row


@router.put("/admin/matches/{match_id}", response_model=MatchRead)
async def update_match(
    match_id: UUID, payload: MatchUpdate,
    actor: UserProfile | Admin = Depends(require_function("sports_content_management")),
    db: AsyncSession = Depends(get_db),
):
    row = await db.scalar(select(SportsMatch).where(SportsMatch.id == match_id).with_for_update())
    if row is None:
        raise HTTPException(status_code=404, detail="Match not found")

    if row.status == "completed":
        if payload.faculty_points is None:
            raise HTTPException(status_code=422, detail="Faculty points are required when editing a completed match")
        standings = await db.scalars(select(FacultyStanding).with_for_update())
        standing_by_id = {standing.id: standing for standing in standings.all()}
        submitted_ids = [item.faculty_id for item in payload.faculty_points]
        if len(submitted_ids) != len(set(submitted_ids)):
            raise HTTPException(status_code=422, detail="Duplicate faculty points were submitted")
        if set(submitted_ids) != set(standing_by_id):
            raise HTTPException(status_code=422, detail="Submit points for every current standings participant")

        previous = {UUID(item["faculty_id"]): item for item in (row.faculty_points or [])}
        if set(previous) != set(standing_by_id):
            raise HTTPException(status_code=409, detail="Previous event points do not match current standings participants")

        results = []
        for item in payload.faculty_points:
            standing = standing_by_id[item.faculty_id]
            old = previous[item.faculty_id]
            standing.men_points += item.men_points - int(old["men_points"])
            standing.women_points += item.women_points - int(old["women_points"])
            if standing.men_points < 0 or standing.women_points < 0:
                raise HTTPException(status_code=409, detail="Updated results would make a faculty total negative")
            results.append({
                "faculty_id": str(standing.id),
                "faculty_name": standing.faculty_name,
                "men_points": item.men_points,
                "women_points": item.women_points,
            })
        row.faculty_points = results

    row.sport = payload.sport
    row.match_date = payload.match_date
    row.venue = payload.venue
    db.add(_audit(actor, "sports.match.updated", "sports_match", row.id, {
        "sport": row.sport, "venue": row.venue, "status": row.status,
    }))
    await db.commit()
    await db.refresh(row)
    return row


@router.delete("/admin/matches/{match_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_match(
    match_id: UUID,
    actor: UserProfile | Admin = Depends(require_function("sports_content_management")),
    db: AsyncSession = Depends(get_db),
):
    row = await db.scalar(select(SportsMatch).where(SportsMatch.id == match_id).with_for_update())
    if row is None:
        raise HTTPException(status_code=404, detail="Match not found")

    if row.status == "completed" and row.faculty_points:
        standings = await db.scalars(select(FacultyStanding).with_for_update())
        standing_by_id = {standing.id: standing for standing in standings.all()}
        for item in row.faculty_points:
            standing_id = UUID(item["faculty_id"])
            standing = standing_by_id.get(standing_id)
            if standing is None:
                raise HTTPException(status_code=409, detail="A faculty from this event no longer exists")
            men_total = standing.men_points - int(item["men_points"])
            women_total = standing.women_points - int(item["women_points"])
            if men_total < 0 or women_total < 0:
                raise HTTPException(status_code=409, detail="Deleting this event would make a faculty total negative")
            standing.men_points = men_total
            standing.women_points = women_total

    db.add(_audit(actor, "sports.match.deleted", "sports_match", row.id, {
        "sport": row.sport, "status": row.status, "faculty_points_reverted": row.faculty_points or [],
    }))
    await db.delete(row)
    await db.commit()


@router.get("/admin/access")
async def sports_management_access(
    _actor: UserProfile | Admin = Depends(require_function("sports_content_management")),
):
    return {"allowed": True}
