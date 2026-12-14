from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from models import Post, Topic, TopicModerator, User, db, utcnow_iso
from services.permissions import can_moderate_topic

topics_bp = Blueprint("topics", __name__)

POSTS_PER_PAGE = 10


def _can_manage_post(topic: Topic, post: Post) -> bool:
    """Проверяет право пользователя на редактирование или удаление сообщения."""
    if not current_user.is_authenticated:
        return False
    return post.user_id == current_user.id or can_moderate_topic(topic, current_user)


def _refresh_topic_last_post_at(topic: Topic) -> None:
    """Пересчитывает дату последнего сообщения темы по актуальным постам в БД."""
    latest = db.session.scalar(
        select(func.max(Post.created_at)).where(Post.topic_id == topic.id)
    )
    topic.last_post_at = latest if latest is not None else topic.created_at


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


@topics_bp.route("/topics/new", methods=["GET", "POST"])
@login_required
def create_topic():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        content = request.form.get("content", "").strip()

        errors: list[str] = []
        if not title:
            errors.append("Заголовок темы не может быть пустым.")
        elif len(title) > 255:
            errors.append("Заголовок темы не должен превышать 255 символов.")

        if not content:
            errors.append("Текст первого сообщения не может быть пустым.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template(
                "new_topic.html",
                title=title,
                content=content,
            ), 400

        now = utcnow_iso()
        topic = Topic(
            user_id=current_user.id,
            title=title,
            created_at=now,
            last_post_at=now,
        )
        db.session.add(topic)
        db.session.flush()

        first_post = Post(
            topic_id=topic.id,
            user_id=current_user.id,
            content=content,
            created_at=now,
        )
        db.session.add(first_post)
        db.session.commit()

        flash("Новая тема успешно создана!", "success")
        return redirect(url_for("topics.topic_detail", topic_id=topic.id))

    return render_template("new_topic.html", title="", content="")


@topics_bp.get("/topics/<int:topic_id>")
def topic_detail(topic_id: int):
    topic = db.session.scalar(
        select(Topic)
        .options(
            selectinload(Topic.author),
            selectinload(Topic.moderators),
        )
        .where(Topic.id == topic_id)
    )
    if topic is None:
        abort(404)

    page = request.args.get("page", 1, type=int)
    if page < 1:
        page = 1

    stmt = (
        select(Post)
        .options(
            selectinload(Post.author),
            selectinload(Post.reply_to).selectinload(Post.author),
        )
        .where(Post.topic_id == topic.id)
        .order_by(Post.created_at.asc(), Post.id.asc())
    )
    pagination = db.paginate(
        stmt,
        page=page,
        per_page=POSTS_PER_PAGE,
        error_out=False,
    )

    if pagination.pages > 0 and page > pagination.pages:
        return redirect(
            url_for("topics.topic_detail", topic_id=topic.id, page=pagination.pages)
        )

    first_post_id = db.session.scalar(
        select(Post.id)
        .where(Post.topic_id == topic.id)
        .order_by(Post.created_at.asc(), Post.id.asc())
        .limit(1)
    )

    reply_to_post: Post | None = None
    reply_to_id = request.args.get("reply_to", type=int)
    if reply_to_id:
        reply_to_post = db.session.scalar(
            select(Post)
            .options(selectinload(Post.author))
            .where(Post.id == reply_to_id, Post.topic_id == topic.id)
        )

    edit_post: Post | None = None
    edit_post_id = request.args.get("edit_post", type=int)
    if edit_post_id:
        candidate = db.session.scalar(
            select(Post).where(Post.id == edit_post_id, Post.topic_id == topic.id)
        )
        if candidate is not None and _can_manage_post(topic, candidate):
            edit_post = candidate

    return render_template(
        "topic.html",
        topic=topic,
        posts=pagination.items,
        pagination=pagination,
        first_post_id=first_post_id,
        reply_to_post=reply_to_post,
        edit_post=edit_post,
        is_moderator=can_moderate_topic(topic, current_user),
        topic_moderator_ids={tm.user_id for tm in topic.moderators},
    )


@topics_bp.post("/topics/<int:topic_id>/posts")
@login_required
def create_post(topic_id: int):
    topic = db.session.get(Topic, topic_id)
    if topic is None:
        abort(404)

    is_mod = can_moderate_topic(topic, current_user)
    if topic.locked_at is not None and not is_mod:
        flash("Тема закрыта для новых сообщений.", "warning")
        return redirect(url_for("topics.topic_detail", topic_id=topic.id))

    content = request.form.get("content", "").strip()
    reply_to_id = request.form.get("reply_to_id", type=int)

    if not content:
        flash("Текст сообщения не может быть пустым.", "danger")
        return redirect(
            url_for(
                "topics.topic_detail",
                topic_id=topic.id,
                reply_to=reply_to_id if reply_to_id else None,
            )
        )

    valid_reply_to_id: int | None = None
    if reply_to_id:
        parent_post = db.session.scalar(
            select(Post).where(Post.id == reply_to_id, Post.topic_id == topic.id)
        )
        if parent_post is None:
            flash("Сообщение для ответа не найдено в этой теме.", "danger")
            return redirect(url_for("topics.topic_detail", topic_id=topic.id))
        valid_reply_to_id = parent_post.id

    now = utcnow_iso()
    post = Post(
        topic_id=topic.id,
        user_id=current_user.id,
        reply_to_id=valid_reply_to_id,
        content=content,
        created_at=now,
    )
    db.session.add(post)
    topic.last_post_at = now
    db.session.commit()

    target_page = _get_post_page(topic.id, post.id)
    flash("Сообщение добавлено.", "success")
    return redirect(
        f"{url_for('topics.topic_detail', topic_id=topic.id, page=target_page)}#post-{post.id}"
    )


@topics_bp.post("/topics/<int:topic_id>/posts/<int:post_id>/edit")
@login_required
def edit_post(topic_id: int, post_id: int):
    topic = db.session.get(Topic, topic_id)
    if topic is None:
        abort(404)

    post = db.session.scalar(
        select(Post).where(Post.id == post_id, Post.topic_id == topic.id)
    )
    if post is None:
        abort(404)

    if not _can_manage_post(topic, post):
        abort(403)

    page = request.form.get("page", 1, type=int) or 1
    if topic.locked_at is not None and not can_moderate_topic(topic, current_user):
        flash("Нельзя редактировать сообщения в закрытой теме.", "warning")
        return redirect(
            f"{url_for('topics.topic_detail', topic_id=topic.id, page=page)}#post-{post.id}"
        )

    content = request.form.get("content", "").strip()
    if not content:
        flash("Текст сообщения не может быть пустым.", "danger")
        return redirect(
            f"{url_for('topics.topic_detail', topic_id=topic.id, page=page, edit_post=post.id)}#post-{post.id}"
        )

    post.content = content
    post.updated_at = utcnow_iso()
    db.session.commit()

    flash("Сообщение обновлено.", "success")
    return redirect(
        f"{url_for('topics.topic_detail', topic_id=topic.id, page=page)}#post-{post.id}"
    )


@topics_bp.post("/topics/<int:topic_id>/posts/<int:post_id>/delete")
@login_required
def delete_post(topic_id: int, post_id: int):
    topic = db.session.get(Topic, topic_id)
    if topic is None:
        abort(404)

    post = db.session.scalar(
        select(Post).where(Post.id == post_id, Post.topic_id == topic.id)
    )
    if post is None:
        abort(404)

    if not _can_manage_post(topic, post):
        abort(403)

    page = request.form.get("page", 1, type=int) or 1
    if topic.locked_at is not None and not can_moderate_topic(topic, current_user):
        flash("Нельзя удалять сообщения в закрытой теме.", "warning")
        return redirect(url_for("topics.topic_detail", topic_id=topic.id, page=page))

    total_posts = db.session.scalar(
        select(func.count(Post.id)).where(Post.topic_id == topic.id)
    )

    # Если это единственное сообщение в теме — удаляем саму тему целиком
    if total_posts == 1:
        db.session.delete(topic)
        db.session.commit()
        flash("Единственное сообщение удалено вместе с темой.", "info")
        return redirect(url_for("main.index"))

    try:
        db.session.delete(post)
        db.session.flush()
        _refresh_topic_last_post_at(topic)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash(
            "Невозможно удалить сообщение, так как на него есть ответы в теме.",
            "danger",
        )
        return redirect(
            f"{url_for('topics.topic_detail', topic_id=topic.id, page=page)}#post-{post.id}"
        )

    flash("Сообщение удалено.", "success")
    return redirect(url_for("topics.topic_detail", topic_id=topic.id, page=page))


@topics_bp.post("/topics/<int:topic_id>/toggle-lock")
@login_required
def toggle_topic_lock(topic_id: int):
    topic = db.session.get(Topic, topic_id)
    if topic is None:
        abort(404)

    if not can_moderate_topic(topic, current_user):
        abort(403)

    page = request.form.get("page", 1, type=int) or 1
    if topic.locked_at is None:
        topic.locked_at = utcnow_iso()
        flash("Тема закрыта для новых сообщений.", "info")
    else:
        topic.locked_at = None
        flash("Тема снова открыта.", "success")

    db.session.commit()
    return redirect(url_for("topics.topic_detail", topic_id=topic.id, page=page))


@topics_bp.get("/topics/<int:topic_id>/moderators")
@login_required
def manage_topic_moderators(topic_id: int):
    if current_user.role != "admin":
        abort(403)

    topic = db.session.scalar(
        select(Topic)
        .options(
            selectinload(Topic.author),
            selectinload(Topic.moderators).selectinload(TopicModerator.user),
            selectinload(Topic.moderators).selectinload(TopicModerator.assigner),
        )
        .where(Topic.id == topic_id)
    )
    if topic is None:
        abort(404)

    existing_mod_ids = {tm.user_id for tm in topic.moderators}
    # Исключаем текущего админа (ограничение БД assigned_by <> user_id) и уже назначенных модераторов
    excluded_ids = existing_mod_ids | {current_user.id}

    candidates = db.session.scalars(
        select(User)
        .where(User.id.not_in(excluded_ids))
        .order_by(User.username.asc())
    ).all()

    moderators = sorted(
        topic.moderators,
        key=lambda tm: (tm.assigned_at, tm.user_id),
        reverse=True,
    )

    return render_template(
        "topic_moderators.html",
        topic=topic,
        moderators=moderators,
        candidates=candidates,
    )


@topics_bp.post("/topics/<int:topic_id>/moderators/add")
@login_required
def add_topic_moderator(topic_id: int):
    if current_user.role != "admin":
        abort(403)

    topic = db.session.get(Topic, topic_id)
    if topic is None:
        abort(404)

    user_id = request.form.get("user_id", type=int)
    if not user_id:
        flash("Выберите пользователя для назначения модератором.", "danger")
        return redirect(url_for("topics.manage_topic_moderators", topic_id=topic.id))

    if user_id == current_user.id:
        flash("Нельзя назначить модератором самого себя.", "danger")
        return redirect(url_for("topics.manage_topic_moderators", topic_id=topic.id))

    target_user = db.session.get(User, user_id)
    if target_user is None:
        flash("Выбранный пользователь не найден.", "danger")
        return redirect(url_for("topics.manage_topic_moderators", topic_id=topic.id))

    existing = db.session.scalar(
        select(TopicModerator).where(
            TopicModerator.topic_id == topic.id,
            TopicModerator.user_id == target_user.id,
        )
    )
    if existing is not None:
        flash(
            f"Пользователь {target_user.username} уже является модератором этой темы.",
            "warning",
        )
        return redirect(url_for("topics.manage_topic_moderators", topic_id=topic.id))

    tm = TopicModerator(
        topic_id=topic.id,
        user_id=target_user.id,
        assigned_by=current_user.id,
        assigned_at=utcnow_iso(),
    )
    db.session.add(tm)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash("Не удалось назначить модератора из-за ограничения целостности данных.", "danger")
        return redirect(url_for("topics.manage_topic_moderators", topic_id=topic.id))

    flash(
        f"Пользователь {target_user.username} назначен модератором темы.",
        "success",
    )
    return redirect(url_for("topics.manage_topic_moderators", topic_id=topic.id))


@topics_bp.post("/topics/<int:topic_id>/moderators/<int:user_id>/remove")
@login_required
def remove_topic_moderator(topic_id: int, user_id: int):
    if current_user.role != "admin":
        abort(403)

    topic = db.session.get(Topic, topic_id)
    if topic is None:
        abort(404)

    tm = db.session.scalar(
        select(TopicModerator)
        .options(selectinload(TopicModerator.user))
        .where(
            TopicModerator.topic_id == topic.id,
            TopicModerator.user_id == user_id,
        )
    )
    if tm is None:
        abort(404)

    username = tm.user.username if tm.user else f"ID {user_id}"
    db.session.delete(tm)
    db.session.commit()

    flash(f"Права модератора темы сняты с пользователя {username}.", "info")
    return redirect(url_for("topics.manage_topic_moderators", topic_id=topic.id))
