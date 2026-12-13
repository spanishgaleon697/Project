from flask import Blueprint, redirect, render_template, request, url_for
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from models import Post, Topic, TopicModerator, db

search_bp = Blueprint("search", __name__)

RESULTS_PER_PAGE = 10
POSTS_PER_PAGE = 10


def _escape_like(value: str) -> str:
    """Экранирует спецсимволы LIKE (% и _) для безопасного поиска подстроки."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _get_post_page(topic_id: int, post_id: int) -> int:
    """Вычисляет номер страницы темы, на которой находится указанное сообщение."""
    position = db.session.scalar(
        select(func.count(Post.id)).where(
            Post.topic_id == topic_id,
            Post.id <= post_id,
        )
    )
    if not position or position < 1:
        return 1
    return (position - 1) // POSTS_PER_PAGE + 1


@search_bp.get("/search")
def search():
    q = request.args.get("q", "").strip()
    scope = request.args.get("scope", "all").strip()
    if scope not in ("all", "topics", "posts"):
        scope = "all"

    page = request.args.get("page", 1, type=int)
    if page < 1:
        page = 1

    if not q:
        return render_template(
            "search.html",
            q="",
            scope=scope,
            topics=[],
            posts=[],
            post_pages={},
            topics_total=0,
            posts_total=0,
            pagination=None,
        )

    pattern = f"%{_escape_like(q.casefold())}%"
    topic_title_cond = func.unicode_lower(Topic.title).like(pattern, escape="\\")
    post_content_cond = func.unicode_lower(Post.content).like(pattern, escape="\\")

    topics_stmt = (
        select(Topic)
        .options(
            selectinload(Topic.author),
            selectinload(Topic.moderators).selectinload(TopicModerator.user),
        )
        .where(topic_title_cond)
        .order_by(Topic.last_post_at.desc(), Topic.id.desc())
    )

    posts_stmt = (
        select(Post)
        .options(
            selectinload(Post.author),
            selectinload(Post.topic),
        )
        .where(post_content_cond)
        .order_by(Post.created_at.desc(), Post.id.desc())
    )

    topics_total = (
        db.session.scalar(select(func.count(Topic.id)).where(topic_title_cond)) or 0
    )
    posts_total = (
        db.session.scalar(select(func.count(Post.id)).where(post_content_cond)) or 0
    )

    topics = []
    posts = []
    pagination = None

    if scope == "topics":
        pagination = db.paginate(
            topics_stmt,
            page=page,
            per_page=RESULTS_PER_PAGE,
            error_out=False,
        )
        if pagination.pages > 0 and page > pagination.pages:
            return redirect(
                url_for("search.search", q=q, scope=scope, page=pagination.pages)
            )
        topics = pagination.items
    elif scope == "posts":
        pagination = db.paginate(
            posts_stmt,
            page=page,
            per_page=RESULTS_PER_PAGE,
            error_out=False,
        )
        if pagination.pages > 0 and page > pagination.pages:
            return redirect(
                url_for("search.search", q=q, scope=scope, page=pagination.pages)
            )
        posts = pagination.items
    else:
        topics = db.session.scalars(topics_stmt.limit(5)).all()
        posts = db.session.scalars(posts_stmt.limit(5)).all()

    post_pages = {post.id: _get_post_page(post.topic_id, post.id) for post in posts}

    return render_template(
        "search.html",
        q=q,
        scope=scope,
        topics=topics,
        posts=posts,
        post_pages=post_pages,
        topics_total=topics_total,
        posts_total=posts_total,
        pagination=pagination,
    )
