from flask import Blueprint, redirect, render_template, request, url_for
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from models import Topic, TopicModerator, db

main_bp = Blueprint("main", __name__)

TOPICS_PER_PAGE = 10


@main_bp.get("/")
def index():
    page = request.args.get("page", 1, type=int)
    if page < 1:
        page = 1

    stmt = (
        select(Topic)
        .options(
            selectinload(Topic.author),
            selectinload(Topic.moderators).selectinload(TopicModerator.user),
        )
        .order_by(Topic.last_post_at.desc(), Topic.id.desc())
    )
    pagination = db.paginate(
        stmt,
        page=page,
        per_page=TOPICS_PER_PAGE,
        error_out=False,
    )

    if pagination.pages > 0 and page > pagination.pages:
        return redirect(url_for("main.index", page=pagination.pages))

    return render_template(
        "index.html",
        topics=pagination.items,
        pagination=pagination,
    )
