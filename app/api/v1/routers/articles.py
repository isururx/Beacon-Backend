from datetime import datetime, timedelta, timezone
from typing import Optional
from uuid import UUID, uuid4
import re

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import delete, desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_profile, require_admin, require_function
from app.core.database import get_db
from app.models.article import Article, ArticleComment, ArticleCategory, ArticleTag, ArticleTagLink
from app.models.admin import Admin, AdminAuditLog
from app.models.user_profile import UserProfile
from app.models.system_function import FunctionAssignment, SystemFunction
from app.services.email import send_email, smtp_is_configured

router = APIRouter()


class ArticleDraftInput(BaseModel):
    title: str = Field(min_length=3, max_length=220)
    content: str = ""
    excerpt: Optional[str] = Field(default=None, max_length=500)
    cover_image_url: Optional[str] = Field(default=None, max_length=2048)
    category_id: Optional[UUID] = None
    is_anonymous: bool = False


class ReviewDecision(BaseModel):
    decision: str
    feedback: Optional[str] = None
    content: Optional[str] = None
    scheduled_at: Optional[datetime] = None


class CategoryInput(BaseModel):
    name: str = Field(min_length=2, max_length=100)


class TagInput(BaseModel):
    name: str = Field(min_length=2, max_length=60)


class CommentInput(BaseModel):
    body: str = Field(min_length=1, max_length=5000)
    parent_id: Optional[UUID] = None


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug[:220] or "article"


def record_review(db: AsyncSession, reviewer: Admin | UserProfile, article: Article, action: str, details: dict | None = None) -> None:
    is_admin = isinstance(reviewer, Admin)
    db.add(AdminAuditLog(
        admin_id=reviewer.id if is_admin else None,
        member_actor_id=None if is_admin else reviewer.id,
        actor_label=reviewer.full_name,
        action=action,
        target_type="article",
        target_id=str(article.id),
        details=details or {},
    ))


def article_data(article: Article) -> dict:
    return {
        "id": str(article.id), "title": article.title, "slug": article.slug,
        "excerpt": article.excerpt, "content": article.content,
        "cover_image_url": article.cover_image_url, "category_id": str(article.category_id) if article.category_id else None,
        "status": article.status, "is_anonymous": article.is_anonymous,
        "is_featured": article.is_featured, "view_count": article.view_count,
        "like_count": article.like_count, "review_feedback": article.review_feedback,
        "reviewer_id": str(article.reviewer_id) if article.reviewer_id else None,
        "reviewer_admin_id": str(article.reviewer_admin_id) if article.reviewer_admin_id else None,
        "scheduled_at": article.scheduled_at.isoformat() if article.scheduled_at else None,
        "published_at": article.published_at.isoformat() if article.published_at else None,
        "created_at": article.created_at.isoformat() if article.created_at else None,
    }


@router.get("")
async def public_articles(
    q: Optional[str] = None,
    category_id: Optional[UUID] = None,
    featured: bool = False,
    sort: str = Query(default="latest", pattern="^(latest|popular)$"),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Article).where(Article.status == "published")
    if q:
        stmt = stmt.where(or_(Article.title.ilike(f"%{q}%"), Article.content.ilike(f"%{q}%")))
    if category_id:
        stmt = stmt.where(Article.category_id == category_id)
    if featured:
        stmt = stmt.where(Article.is_featured.is_(True))
    stmt = stmt.order_by(Article.view_count.desc() if sort == "popular" else desc(Article.published_at))
    articles = (await db.scalars(stmt.limit(60))).all()
    return [article_data(item) for item in articles]


@router.get("/mine")
async def my_articles(profile: UserProfile = Depends(get_current_profile), db: AsyncSession = Depends(get_db)):
    articles = (await db.scalars(select(Article).where(Article.author_id == profile.id).order_by(desc(Article.updated_at)))).all()
    return [article_data(item) for item in articles]


@router.post("")
async def save_draft(payload: ArticleDraftInput, profile: UserProfile = Depends(get_current_profile), db: AsyncSession = Depends(get_db)):
    drafts = await db.scalar(select(Article.id).where(Article.author_id == profile.id, Article.status == "draft").limit(3))
    if drafts is not None:
        count = len((await db.scalars(select(Article.id).where(Article.author_id == profile.id, Article.status == "draft"))).all())
        if count >= 3:
            raise HTTPException(409, "You have reached the default limit of 3 drafts")
    slug = f"{slugify(payload.title)}-{str(uuid4())[:8]}"
    article = Article(author_id=profile.id, title=payload.title, slug=slug, content=payload.content,
        excerpt=payload.excerpt, cover_image_url=payload.cover_image_url, category_id=payload.category_id,
        is_anonymous=payload.is_anonymous, status="draft")
    db.add(article)
    await db.commit()
    await db.refresh(article)
    return article_data(article)


@router.put("/{article_id}")
async def update_draft(article_id: UUID, payload: ArticleDraftInput, profile: UserProfile = Depends(get_current_profile), db: AsyncSession = Depends(get_db)):
    article = await db.get(Article, article_id)
    if article is None or article.author_id != profile.id:
        raise HTTPException(404, "Article not found")
    if article.status not in {"draft", "rejected"}:
        raise HTTPException(409, "Only draft or rejected articles can be edited")
    for key, value in payload.model_dump().items():
        setattr(article, key, value)
    article.status = "draft"
    article.review_feedback = None
    await db.commit()
    return article_data(article)


@router.post("/{article_id}/submit")
async def submit_article(article_id: UUID, background_tasks: BackgroundTasks, profile: UserProfile = Depends(get_current_profile), db: AsyncSession = Depends(get_db)):
    article = await db.get(Article, article_id)
    if article is None or article.author_id != profile.id:
        raise HTTPException(404, "Article not found")
    if article.status not in {"draft", "rejected"}:
        raise HTTPException(409, "Article cannot be submitted in its current state")
    article.status = "pending"
    article.review_locked_by = None
    article.review_locked_by_admin_id = None
    article.review_locked_at = None
    await db.commit()
    if smtp_is_configured():
        reviewer_emails = await db.scalars(
            select(UserProfile.email)
            .join(FunctionAssignment, FunctionAssignment.member_id == UserProfile.id)
            .join(SystemFunction, SystemFunction.id == FunctionAssignment.function_id)
            .where(SystemFunction.key == "article_approval", SystemFunction.is_active.is_(True), UserProfile.account_status == "active")
        )
        for email in set(reviewer_emails.all()):
            background_tasks.add_task(send_email, email, "New article awaiting review — Colombo Beacon", f"A new article \"{article.title}\" has been submitted and is waiting in the Beacon article review queue.")
    return article_data(article)


@router.get("/review-queue")
async def review_queue(reviewer: Admin | UserProfile = Depends(require_function("article_approval")), db: AsyncSession = Depends(get_db)):
    items = (await db.scalars(select(Article).where(Article.status == "pending").order_by(Article.created_at))).all()
    return {"pending_count": len(items), "articles": [article_data(item) for item in items]}


@router.post("/{article_id}/claim")
async def claim_review(article_id: UUID, reviewer: Admin | UserProfile = Depends(require_function("article_approval")), db: AsyncSession = Depends(get_db)):
    article = await db.scalar(select(Article).where(Article.id == article_id).with_for_update())
    if article is None or article.status != "pending":
        raise HTTPException(404, "Pending article not found")
    now = datetime.now(timezone.utc)
    if article.review_locked_at and article.review_locked_at > now - timedelta(minutes=15) and article.review_locked_by != reviewer.id:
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
async def decide_article(article_id: UUID, payload: ReviewDecision, background_tasks: BackgroundTasks, reviewer: Admin | UserProfile = Depends(require_function("article_approval")), db: AsyncSession = Depends(get_db)):
    article = await db.scalar(select(Article).where(Article.id == article_id).with_for_update())
    if article is None or article.status != "pending":
        raise HTTPException(404, "Pending article not found")
    now = datetime.now(timezone.utc)
    owns_lock = (article.review_locked_by_admin_id == reviewer.id) if isinstance(reviewer, Admin) else (article.review_locked_by == reviewer.id)
    if not owns_lock or not article.review_locked_at or article.review_locked_at <= now - timedelta(minutes=15):
        raise HTTPException(409, "An active review lock held by you is required")
    if payload.decision not in {"approve", "reject"}:
        raise HTTPException(422, "Decision must be approve or reject")
    if payload.content is not None:
        article.content = payload.content
    article.reviewer_id = reviewer.id if isinstance(reviewer, UserProfile) else None
    article.reviewer_admin_id = reviewer.id if isinstance(reviewer, Admin) else None
    if payload.decision == "reject" and not (payload.feedback or "").strip():
        raise HTTPException(422, "Feedback is required when rejecting an article")
    article.review_feedback = payload.feedback
    article.review_locked_by = None
    article.review_locked_by_admin_id = None
    article.review_locked_at = None
    if payload.decision == "reject":
        article.status = "rejected"
    elif payload.scheduled_at:
        if payload.scheduled_at <= now:
            article.status = "published"
            article.published_at = now
        else:
            article.status = "scheduled"
            article.scheduled_at = payload.scheduled_at
    else:
        article.status = "published"
        article.published_at = now
    await db.commit()
    author = await db.get(UserProfile, article.author_id)
    if author and smtp_is_configured():
        if payload.decision == "approve":
            subject = "Your article is published — Colombo Beacon"
            body = f"Your article \"{article.title}\" has been approved and is now published on Colombo Beacon.\n\nVisit the Articles page to view and share it."
        else:
            subject = "Your article needs revision — Colombo Beacon"
            body = f"Your article \"{article.title}\" was returned for revision.\n\nReviewer feedback: {payload.feedback}\n\nPlease update your draft and submit it again."
        background_tasks.add_task(send_email, author.email, subject, body)
    return article_data(article)


@router.post("/scheduled/publish-due")
async def publish_due_articles(_admin: Admin = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    """Publish approved articles whose scheduled publication time has arrived.

    Invoke this endpoint from a trusted scheduler using an administrator access token.
    """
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
    return {"published_count": len(due), "article_ids": [str(article.id) for article in due]}


@router.post("/{article_id}/unpublish")
async def unpublish_article(article_id: UUID, reason: str, reviewer: UserProfile = Depends(require_function("article_approval")), db: AsyncSession = Depends(get_db)):
    article = await db.get(Article, article_id)
    if article is None or article.status != "published":
        raise HTTPException(404, "Published article not found")
    if not reason.strip():
        raise HTTPException(422, "A reason is required")
    article.status = "unpublished"
    article.review_feedback = reason.strip()
    await db.commit()
    return article_data(article)


@router.get("/{slug}/public")
async def get_public_article(slug: str, track_view: bool = True, db: AsyncSession = Depends(get_db)):
    article = await db.scalar(select(Article).where(Article.slug == slug, Article.status == "published"))
    if article is None:
        raise HTTPException(404, "Article not found")
    article.view_count += 1
    await db.commit()
    return article_data(article)


@router.post("/{article_id}/like")
async def like_article(article_id: UUID, db: AsyncSession = Depends(get_db)):
    article = await db.get(Article, article_id)
    if article is None or article.status != "published":
        raise HTTPException(404, "Article not found")
    article.like_count += 1
    await db.commit()
    return {"like_count": article.like_count}


@router.get("/{article_id}/comments")
async def list_comments(article_id: UUID, db: AsyncSession = Depends(get_db)):
    article = await db.get(Article, article_id)
    if article is None or article.status != "published":
        raise HTTPException(404, "Article not found")
    rows = (await db.scalars(select(ArticleComment).where(ArticleComment.article_id == article_id, ArticleComment.is_hidden.is_(False)).order_by(ArticleComment.created_at))).all()
    return [{"id": str(c.id), "parent_id": str(c.parent_id) if c.parent_id else None, "body": c.body, "author_id": str(c.author_id), "created_at": c.created_at.isoformat()} for c in rows]


@router.post("/{article_id}/comments")
async def add_comment(article_id: UUID, payload: CommentInput, profile: UserProfile = Depends(get_current_profile), db: AsyncSession = Depends(get_db)):
    article = await db.get(Article, article_id)
    if article is None or article.status != "published":
        raise HTTPException(404, "Article not found")
    if payload.parent_id:
        parent = await db.get(ArticleComment, payload.parent_id)
        if parent is None or parent.article_id != article_id or parent.is_hidden:
            raise HTTPException(404, "Parent comment not found")
    comment = ArticleComment(article_id=article_id, author_id=profile.id, parent_id=payload.parent_id, body=payload.body.strip())
    db.add(comment)
    await db.commit()
    await db.refresh(comment)
    return {"id": str(comment.id), "body": comment.body, "parent_id": str(comment.parent_id) if comment.parent_id else None}
