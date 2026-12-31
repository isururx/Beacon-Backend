from datetime import datetime, timedelta, timezone
from typing import Literal, Optional
from uuid import UUID, uuid4
import re

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, UploadFile, File
from pydantic import BaseModel, Field
from sqlalchemy import delete, desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
import httpx

from app.core.config import settings

from app.api.deps import get_current_profile, require_admin, require_function
from app.core.database import get_db
from app.models.admin import Admin, AdminAuditLog
from app.models.article import Article, ArticleCategory, ArticleComment, ArticleReaction, ArticleTag, ArticleTagLink
from app.models.system_function import FunctionAssignment, SystemFunction
from app.models.user_profile import UserProfile
from app.services.email import send_email, smtp_is_configured

router = APIRouter()


class ArticleDraftInput(BaseModel):
    title: str = Field(min_length=3, max_length=220)
    content: str = Field(default="", max_length=100000)
    excerpt: Optional[str] = Field(default=None, max_length=500)
    cover_image_url: Optional[str] = Field(default=None, max_length=2048)
    category_id: Optional[UUID] = None
    tag_ids: list[UUID] = Field(default_factory=list, max_length=8)
    is_anonymous: bool = False


class ReviewDecision(BaseModel):
    decision: Literal["approve", "reject"]
    feedback: Optional[str] = Field(default=None, max_length=5000)
    content: Optional[str] = Field(default=None, max_length=100000)
    scheduled_at: Optional[datetime] = None


class CategoryInput(BaseModel):
    name: str = Field(min_length=2, max_length=100)


class TagInput(BaseModel):
    name: str = Field(min_length=2, max_length=60)


class UnpublishInput(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)


class CommentInput(BaseModel):
    body: str = Field(min_length=1, max_length=5000)
    parent_id: Optional[UUID] = None


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return (slug[:220] if slug else f"entry-{uuid4().hex[:8]}")


def article_data(article: Article) -> dict:
    return {
        "id": str(article.id),
        "title": article.title,
        "slug": article.slug,
        "excerpt": article.excerpt,
        "content": article.content,
        "cover_image_url": article.cover_image_url,
        "category_id": str(article.category_id) if article.category_id else None,
        "status": article.status,
        "is_anonymous": article.is_anonymous,
        "is_featured": article.is_featured,
        "view_count": article.view_count,
        "like_count": article.like_count,
        "review_feedback": article.review_feedback,
        "reviewer_id": str(article.reviewer_id) if article.reviewer_id else None,
        "reviewer_admin_id": str(article.reviewer_admin_id) if article.reviewer_admin_id else None,
        "scheduled_at": article.scheduled_at.isoformat() if article.scheduled_at else None,
        "published_at": article.published_at.isoformat() if article.published_at else None,
        "created_at": article.created_at.isoformat() if article.created_at else None,
    }


async def validate_category_and_tags(payload: ArticleDraftInput, db: AsyncSession) -> None:
    if payload.category_id:
        category = await db.get(ArticleCategory, payload.category_id)
        if category is None or not category.is_active:
            raise HTTPException(422, "Selected category is unavailable")
    unique_ids = set(payload.tag_ids)
    if unique_ids:
        valid_ids = set((await db.scalars(
            select(ArticleTag.id).where(ArticleTag.id.in_(unique_ids), ArticleTag.is_active.is_(True))
        )).all())
        if valid_ids != unique_ids:
            raise HTTPException(422, "One or more selected tags are invalid")


async def replace_article_tags(article: Article, tag_ids: list[UUID], db: AsyncSession) -> None:
    await db.execute(delete(ArticleTagLink).where(ArticleTagLink.article_id == article.id))
    for tag_id in set(tag_ids):
        db.add(ArticleTagLink(article_id=article.id, tag_id=tag_id))


def record_review(db: AsyncSession, reviewer: Admin | UserProfile, article: Article, action: str, details: dict | None = None) -> None:
    is_admin = isinstance(reviewer, Admin)
    db.add(AdminAuditLog(
        admin_id=reviewer.id if is_admin else None,
        member_actor_id=None if is_admin else reviewer.id,
        actor_label=reviewer.full_name[:200],
        action=action,
        target_type="article",
        target_id=str(article.id),
        details=details or {},
    ))


@router.get("/categories")
async def public_categories(db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(
        select(ArticleCategory).where(ArticleCategory.is_active.is_(True)).order_by(ArticleCategory.name)
    )).all()
    return [{"id": str(row.id), "name": row.name, "slug": row.slug} for row in rows]


@router.post("/categories")
async def create_category(
    payload: CategoryInput,
    _reviewer: Admin | UserProfile = Depends(require_function("article_approval")),
    db: AsyncSession = Depends(get_db),
):
    name = payload.name.strip()
    slug = slugify(name)[:120]
    existing = await db.scalar(select(ArticleCategory).where(
        or_(ArticleCategory.name.ilike(name), ArticleCategory.slug == slug)
    ))
    if existing:
        raise HTTPException(409, "Category already exists")
    category = ArticleCategory(name=name, slug=slug)
    db.add(category)
    await db.commit()
    await db.refresh(category)
    return {"id": str(category.id), "name": category.name, "slug": category.slug}


@router.get("/tags")
async def public_tags(db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(
        select(ArticleTag).where(ArticleTag.is_active.is_(True)).order_by(ArticleTag.name)
    )).all()
    return [{"id": str(row.id), "name": row.name, "slug": row.slug} for row in rows]


@router.post("/tags")
async def create_tag(
    payload: TagInput,
    _reviewer: Admin | UserProfile = Depends(require_function("article_approval")),
    db: AsyncSession = Depends(get_db),
):
    name = payload.name.strip()
    slug = slugify(name)[:80]
    existing = await db.scalar(select(ArticleTag).where(
        or_(ArticleTag.name.ilike(name), ArticleTag.slug == slug)
    ))
    if existing:
        raise HTTPException(409, "Tag already exists")
    tag = ArticleTag(name=name, slug=slug)
    db.add(tag)
    await db.commit()
    await db.refresh(tag)
    return {"id": str(tag.id), "name": tag.name, "slug": tag.slug}


@router.get("")
async def public_articles(
    q: Optional[str] = None,
    category_id: Optional[UUID] = None,
    featured: bool = False,
    sort: str = Query(default="latest", pattern="^(latest|popular)$"),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Article, UserProfile, ArticleCategory).join(UserProfile, UserProfile.id == Article.author_id).outerjoin(ArticleCategory, ArticleCategory.id == Article.category_id).where(Article.status == "published")
    if q:
        stmt = stmt.where(or_(Article.title.ilike(f"%{q}%"), Article.content.ilike(f"%{q}%")))
    if category_id:
        stmt = stmt.where(Article.category_id == category_id)
    if featured:
        stmt = stmt.where(Article.is_featured.is_(True))
    stmt = stmt.order_by(Article.view_count.desc() if sort == "popular" else desc(Article.published_at))
    rows = (await db.execute(stmt.limit(60))).all()
    return [{**article_data(article), "author_name": "Beacon Contributor" if article.is_anonymous else author.full_name, "category_name": category.name if category else None} for article, author, category in rows]


@router.get("/mine")
async def my_articles(profile: UserProfile = Depends(get_current_profile), db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(
        select(Article).where(Article.author_id == profile.id).order_by(desc(Article.updated_at))
    )).all()
    output = []
    for article in rows:
        tag_rows = (await db.execute(
            select(ArticleTag.id, ArticleTag.name, ArticleTag.slug)
            .join(ArticleTagLink, ArticleTagLink.tag_id == ArticleTag.id)
            .where(ArticleTagLink.article_id == article.id)
        )).all()
        output.append({**article_data(article), "tags": [{"id": str(tag.id), "name": tag.name, "slug": tag.slug} for tag in tag_rows]})
    return output


@router.post("")
async def save_draft(
    payload: ArticleDraftInput,
    profile: UserProfile = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    draft_ids = (await db.scalars(
        select(Article.id).where(Article.author_id == profile.id, Article.status == "draft")
    )).all()
    if len(draft_ids) >= 3:
        raise HTTPException(409, "You have reached the default limit of 3 drafts")
    if len(payload.title.strip()) < 3:
        raise HTTPException(422, "Article title must contain at least 3 characters")
    await validate_category_and_tags(payload, db)
    article = Article(
        author_id=profile.id,
        title=payload.title.strip(),
        slug=f"{slugify(payload.title)}-{str(uuid4())[:8]}",
        content=payload.content,
        excerpt=payload.excerpt,
        cover_image_url=payload.cover_image_url,
        category_id=payload.category_id,
        is_anonymous=payload.is_anonymous,
        status="draft",
    )
    db.add(article)
    await db.flush()
    await replace_article_tags(article, payload.tag_ids, db)
    await db.commit()
    await db.refresh(article)
    return article_data(article)


@router.put("/{article_id}")
async def update_draft(
    article_id: UUID,
    payload: ArticleDraftInput,
    profile: UserProfile = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    article = await db.get(Article, article_id)
    if article is None or article.author_id != profile.id:
        raise HTTPException(404, "Article not found")
    if article.status not in {"draft", "rejected"}:
        raise HTTPException(409, "Only draft or rejected articles can be edited")
    if len(payload.title.strip()) < 3:
        raise HTTPException(422, "Article title must contain at least 3 characters")
    await validate_category_and_tags(payload, db)
    for key, value in payload.model_dump(exclude={"tag_ids"}).items():
        setattr(article, key, value)
    article.title = article.title.strip()
    article.status = "draft"
    article.review_feedback = None
    await replace_article_tags(article, payload.tag_ids, db)
    await db.commit()
    return article_data(article)


@router.post("/{article_id}/submit")
async def submit_article(
    article_id: UUID,
    background_tasks: BackgroundTasks,
    profile: UserProfile = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    article = await db.get(Article, article_id)
    if article is None or article.author_id != profile.id:
        raise HTTPException(404, "Article not found")
    if article.status not in {"draft", "rejected"}:
        raise HTTPException(409, "Article cannot be submitted in its current state")
    if not article.content.strip():
        raise HTTPException(422, "Write some article content before submitting")
    article.status = "pending"
    article.review_locked_by = None
    article.review_locked_by_admin_id = None
    article.review_locked_at = None
    await db.commit()

    if smtp_is_configured():
        emails = await db.scalars(
            select(UserProfile.email)
            .join(FunctionAssignment, FunctionAssignment.member_id == UserProfile.id)
            .join(SystemFunction, SystemFunction.id == FunctionAssignment.function_id)
            .where(
                SystemFunction.key == "article_approval",
                SystemFunction.is_active.is_(True),
                UserProfile.account_status == "active",
            )
        )
        admin_emails = await db.scalars(select(Admin.email).where(Admin.is_active.is_(True), Admin.email.is_not(None)))
        for email in set(emails.all()) | set(admin_emails.all()):
            if not email:
                continue
            background_tasks.add_task(
                send_email,
                email,
                "New article awaiting review — Colombo Beacon",
                f'A new article "{article.title}" has been submitted and is waiting in the Beacon article review queue.',
            )
    return article_data(article)


@router.get("/review-queue")
async def review_queue(
    _reviewer: Admin | UserProfile = Depends(require_function("article_approval")),
    db: AsyncSession = Depends(get_db),
):
    rows = (await db.scalars(
        select(Article).where(Article.status == "pending").order_by(Article.created_at)
    )).all()
    return {"pending_count": len(rows), "articles": [article_data(article) for article in rows]}


@router.post("/{article_id}/claim")
async def claim_review(
    article_id: UUID,
    reviewer: Admin | UserProfile = Depends(require_function("article_approval")),
    db: AsyncSession = Depends(get_db),
):
    article = await db.scalar(select(Article).where(Article.id == article_id).with_for_update())
    if article is None or article.status != "pending":
        raise HTTPException(404, "Pending article not found")
    now = datetime.now(timezone.utc)
    owns_lock = (
        article.review_locked_by_admin_id == reviewer.id
        if isinstance(reviewer, Admin)
        else article.review_locked_by == reviewer.id
    )
    if article.review_locked_at and article.review_locked_at > now - timedelta(minutes=15) and not owns_lock:
        raise HTTPException(409, "This article is currently being reviewed by another reviewer")
    if isinstance(reviewer, Admin):
        article.review_locked_by_admin_id = reviewer.id
        article.review_locked_by = None
    else:
        article.review_locked_by = reviewer.id
        article.review_locked_by_admin_id = None
    article.review_locked_at = now
    await db.commit()
    return {"locked": True, "expires_in_seconds": 900}


@router.post("/{article_id}/decision")
async def decide_article(
    article_id: UUID,
    payload: ReviewDecision,
    background_tasks: BackgroundTasks,
    reviewer: Admin | UserProfile = Depends(require_function("article_approval")),
    db: AsyncSession = Depends(get_db),
):
    article = await db.scalar(select(Article).where(Article.id == article_id).with_for_update())
    if article is None or article.status != "pending":
        raise HTTPException(404, "Pending article not found")
    now = datetime.now(timezone.utc)
    owns_lock = (
        article.review_locked_by_admin_id == reviewer.id
        if isinstance(reviewer, Admin)
        else article.review_locked_by == reviewer.id
    )
    if not owns_lock or not article.review_locked_at or article.review_locked_at <= now - timedelta(minutes=15):
        raise HTTPException(409, "An active review lock held by you is required")
    if payload.decision == "reject" and not (payload.feedback or "").strip():
        raise HTTPException(422, "Feedback is required when rejecting an article")
    if payload.scheduled_at and payload.scheduled_at.tzinfo is None:
        raise HTTPException(422, "Scheduled publication must include a timezone")
    reviewed_content = payload.content if payload.content is not None else article.content
    if payload.decision == "approve" and not reviewed_content.strip():
        raise HTTPException(422, "An article must contain content before it can be approved")
    if payload.content is not None:
        article.content = payload.content
    article.reviewer_id = reviewer.id if isinstance(reviewer, UserProfile) else None
    article.reviewer_admin_id = reviewer.id if isinstance(reviewer, Admin) else None
    article.review_feedback = payload.feedback
    if payload.decision == "reject":
        article.scheduled_at = None
    article.review_locked_by = None
    article.review_locked_by_admin_id = None
    article.review_locked_at = None
    if payload.decision == "reject":
        article.status = "rejected"
    elif payload.scheduled_at and payload.scheduled_at > now:
        article.status = "scheduled"
        article.scheduled_at = payload.scheduled_at
    else:
        article.status = "published"
        article.published_at = now
        article.scheduled_at = None

    record_review(
        db,
        reviewer,
        article,
        "article.approved" if payload.decision == "approve" else "article.rejected",
        {"feedback": payload.feedback, "scheduled_at": article.scheduled_at.isoformat() if article.scheduled_at else None},
    )
    await db.commit()

    author = await db.get(UserProfile, article.author_id)
    if author and smtp_is_configured():
        if payload.decision == "approve":
            if article.status == "scheduled":
                subject = "Your article has been scheduled — Colombo Beacon"
                body = f'Your article "{article.title}" has been approved and scheduled for {article.scheduled_at.isoformat()}.'
            else:
                subject = "Your article is published — Colombo Beacon"
                body = f'Your article "{article.title}" has been approved and is now published on Colombo Beacon.'
        else:
            subject = "Your article needs revision — Colombo Beacon"
            body = f'Your article "{article.title}" was returned for revision.\n\nReviewer feedback: {payload.feedback}'
        background_tasks.add_task(send_email, author.email, subject, body)
    return article_data(article)


@router.post("/scheduled/publish-due")
async def publish_due_articles(
    background_tasks: BackgroundTasks,
    _admin: Admin = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    """Publish due articles. Call from a trusted scheduler using an admin session."""
    now = datetime.now(timezone.utc)
    due = (await db.scalars(
        select(Article)
        .where(Article.status == "scheduled", Article.scheduled_at <= now)
        .with_for_update(skip_locked=True)
    )).all()
    for article in due:
        article.status = "published"
        article.published_at = now
    await db.commit()
    if smtp_is_configured():
        for article in due:
            author = await db.get(UserProfile, article.author_id)
            if author:
                background_tasks.add_task(send_email, author.email, "Your scheduled article is now live — Colombo Beacon", f'Your article "{article.title}" has now been published on Colombo Beacon.')
    return {"published_count": len(due), "article_ids": [str(article.id) for article in due]}


@router.post("/{article_id}/unpublish")
async def unpublish_article(
    article_id: UUID,
    payload: UnpublishInput,
    reviewer: Admin | UserProfile = Depends(require_function("article_approval")),
    db: AsyncSession = Depends(get_db),
):
    article = await db.get(Article, article_id)
    if article is None or article.status != "published":
        raise HTTPException(404, "Published article not found")
    article.status = "unpublished"
    article.review_feedback = payload.reason.strip()
    record_review(db, reviewer, article, "article.unpublished", {"reason": payload.reason.strip()})
    await db.commit()
    return article_data(article)


@router.get("/{slug}/public")
async def get_public_article(
    slug: str,
    track_view: bool = True,
    db: AsyncSession = Depends(get_db),
):
    row = (await db.execute(
        select(Article, UserProfile, ArticleCategory)
        .join(UserProfile, UserProfile.id == Article.author_id)
        .outerjoin(ArticleCategory, ArticleCategory.id == Article.category_id)
        .where(Article.slug == slug, Article.status == "published")
    )).first()
    if row is None:
        raise HTTPException(404, "Article not found")
    article, author, category = row
    if track_view:
        article.view_count += 1
        await db.commit()
    return {**article_data(article), "author_name": "Beacon Contributor" if article.is_anonymous else author.full_name, "category_name": category.name if category else None}


@router.get("/{article_id}/comments")
async def list_comments(article_id: UUID, db: AsyncSession = Depends(get_db)):
    article = await db.get(Article, article_id)
    if article is None or article.status != "published":
        raise HTTPException(404, "Article not found")
    rows = (await db.execute(
        select(ArticleComment, UserProfile)
        .join(UserProfile, UserProfile.id == ArticleComment.author_id)
        .where(ArticleComment.article_id == article_id, ArticleComment.is_hidden.is_(False))
        .order_by(ArticleComment.created_at)
    )).all()
    return [{
        "id": str(comment.id),
        "parent_id": str(comment.parent_id) if comment.parent_id else None,
        "body": comment.body,
        "author_id": str(comment.author_id),
        "author_name": author.full_name,
        "created_at": comment.created_at.isoformat(),
    } for comment, author in rows]

@router.post("/{article_id}/comments")
async def add_comment(
    article_id: UUID,
    payload: CommentInput,
    profile: UserProfile = Depends(get_current_profile),
    db: AsyncSession = Depends(get_db),
):
    article = await db.get(Article, article_id)
    if article is None or article.status != "published":
        raise HTTPException(404, "Article not found")
    if payload.parent_id:
        parent = await db.get(ArticleComment, payload.parent_id)
        if parent is None or parent.article_id != article_id or parent.is_hidden:
            raise HTTPException(404, "Parent comment not found")
    if not payload.body.strip():
        raise HTTPException(422, "Comment cannot be empty")
    comment = ArticleComment(
        article_id=article_id,
        author_id=profile.id,
        parent_id=payload.parent_id,
        body=payload.body.strip(),
    )
    db.add(comment)
    await db.commit()
    await db.refresh(comment)
    return {"id": str(comment.id), "body": comment.body, "parent_id": str(comment.parent_id) if comment.parent_id else None}


@router.post("/media")
async def upload_article_media(
    file: UploadFile = File(...),
    profile: UserProfile = Depends(get_current_profile),
):
    """Upload an article image to the configured public Supabase Storage bucket."""
    allowed_types = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp", "image/gif": "gif"}
    extension = allowed_types.get(file.content_type or "")
    if not extension:
        raise HTTPException(415, "Only JPG, PNG, WEBP and GIF images are supported")
    content = await file.read(5 * 1024 * 1024 + 1)
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(413, "Article images must be 5 MB or smaller")
    if not content:
        raise HTTPException(422, "The selected image is empty")
    # Do not trust the browser-supplied Content-Type: verify the actual file signature.
    valid_signature = (
        (extension == "jpg" and content.startswith(b"\\xff\\xd8\\xff"))
        or (extension == "png" and content.startswith(b"\\x89PNG\\r\\n\\x1a\\n"))
        or (extension == "gif" and content[:6] in {b"GIF87a", b"GIF89a"})
        or (extension == "webp" and len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP")
    )
    if not valid_signature:
        raise HTTPException(415, "The uploaded file does not match its declared image format")
    if not settings.SUPABASE_URL or not settings.SUPABASE_SERVICE_ROLE_KEY:
        raise HTTPException(503, "Article media storage is not configured")
    bucket = settings.ARTICLE_MEDIA_BUCKET
    object_name = f"articles/{profile.id}/{uuid4().hex}.{extension}"
    endpoint = f"{settings.SUPABASE_URL.rstrip('/')}/storage/v1/object/{bucket}/{object_name}"
    headers = {
        "Authorization": f"Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}",
        "apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
        "Content-Type": file.content_type or "application/octet-stream",
        "x-upsert": "false",
    }
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(endpoint, content=content, headers=headers)
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(502, "Image storage rejected the upload") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(502, "Could not reach article image storage") from exc
    public_url = f"{settings.SUPABASE_URL.rstrip('/')}/storage/v1/object/public/{bucket}/{object_name}"
    return {"url": public_url, "path": object_name}

@router.get("/manage")
async def manage_articles(_reviewer: Admin | UserProfile = Depends(require_function("article_approval")), status: Optional[str] = None, db: AsyncSession = Depends(get_db)):
    stmt = select(Article).order_by(desc(Article.updated_at)).limit(200)
    if status:
        stmt = stmt.where(Article.status == status)
    return [article_data(article) for article in (await db.scalars(stmt)).all()]

@router.patch("/{article_id}/featured")
async def set_article_featured(article_id: UUID, payload: dict, reviewer: Admin | UserProfile = Depends(require_function("article_approval")), db: AsyncSession = Depends(get_db)):
    article = await db.get(Article, article_id)
    if article is None or article.status != "published":
        raise HTTPException(404, "Published article not found")
    if not isinstance(payload.get("is_featured"), bool):
        raise HTTPException(422, "is_featured must be a boolean")
    article.is_featured = payload["is_featured"]
    record_review(db, reviewer, article, "article.featured" if article.is_featured else "article.unfeatured")
    await db.commit()
    return article_data(article)

@router.post("/{article_id}/like")
async def toggle_article_like(article_id: UUID, profile: UserProfile = Depends(get_current_profile), db: AsyncSession = Depends(get_db)):
    article = await db.get(Article, article_id)
    if article is None or article.status != "published":
        raise HTTPException(404, "Article not found")
    reaction = await db.scalar(select(ArticleReaction).where(ArticleReaction.article_id == article_id, ArticleReaction.member_id == profile.id))
    if reaction:
        await db.delete(reaction)
        article.like_count = max(0, article.like_count - 1)
        liked = False
    else:
        db.add(ArticleReaction(article_id=article_id, member_id=profile.id))
        article.like_count += 1
        liked = True
    await db.commit()
    return {"liked": liked, "like_count": article.like_count}

@router.post("/comments/{comment_id}/hide")
async def hide_article_comment(comment_id: UUID, payload: dict, reviewer: Admin | UserProfile = Depends(require_function("article_approval")), db: AsyncSession = Depends(get_db)):
    comment = await db.get(ArticleComment, comment_id)
    if comment is None:
        raise HTTPException(404, "Comment not found")
    if not isinstance(payload.get("hidden"), bool):
        raise HTTPException(422, "hidden must be a boolean")
    comment.is_hidden = payload["hidden"]
    article = await db.get(Article, comment.article_id)
    if article:
        record_review(db, reviewer, article, "article.comment_hidden" if comment.is_hidden else "article.comment_restored", {"comment_id": str(comment.id)})
    await db.commit()
    return {"id": str(comment.id), "hidden": comment.is_hidden}

@router.get("/{article_id}/like-status")
async def article_like_status(article_id: UUID, profile: UserProfile = Depends(get_current_profile), db: AsyncSession = Depends(get_db)):
    article = await db.get(Article, article_id)
    if article is None or article.status != "published":
        raise HTTPException(404, "Article not found")
    liked = await db.scalar(select(ArticleReaction.id).where(ArticleReaction.article_id == article_id, ArticleReaction.member_id == profile.id))
    return {"liked": liked is not None, "like_count": article.like_count}

@router.delete("/{article_id}")
async def delete_own_article(article_id: UUID, profile: UserProfile = Depends(get_current_profile), db: AsyncSession = Depends(get_db)):
    article = await db.get(Article, article_id)
    if article is None or article.author_id != profile.id:
        raise HTTPException(404, "Article not found")
    if article.status not in {"draft", "rejected"}:
        raise HTTPException(409, "Only draft or rejected articles can be deleted")
    await db.delete(article)
    await db.commit()
    return {"deleted": True}