from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    Integer,
    PrimaryKeyConstraint,
    Text,
    UniqueConstraint,
    and_,
    asc,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import ISOUTCDateTime, db, utcnow_iso

if TYPE_CHECKING:
    from .topic import Topic
    from .user import User


class Post(db.Model):
    """Сообщения (посты) внутри тем с поддержкой ответов в рамках одной темы."""

    __tablename__ = "posts"
    __table_args__ = (
        # pk_posts: автоинкрементный первичный ключ сообщения
        PrimaryKeyConstraint("id", name="pk_posts"),
        # uq_posts_id_topic: технический ключ (id, topic_id) для составного FK ответов
        UniqueConstraint("id", "topic_id", name="uq_posts_id_topic"),
        # fk_posts_topic: при удалении темы каскадно удаляются все ее сообщения
        ForeignKeyConstraint(
            ["topic_id"],
            ["topics.id"],
            name="fk_posts_topic",
            ondelete="CASCADE",
        ),
        # fk_posts_user: при удалении автора сообщение остается с user_id = NULL
        ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_posts_user",
            ondelete="SET NULL",
        ),
        # fk_posts_reply_same_topic: отвечать можно только на пост из той же темы
        ForeignKeyConstraint(
            ["reply_to_id", "topic_id"],
            ["posts.id", "posts.topic_id"],
            name="fk_posts_reply_same_topic",
            ondelete="RESTRICT",
        ),
        # ck_posts_not_reply_to_self: запрет ответа сообщения на самого себя
        CheckConstraint(
            "reply_to_id IS NULL OR reply_to_id <> id",
            name="ck_posts_not_reply_to_self",
        ),
        # ck_posts_content_not_blank: запрет пустого текста сообщения
        CheckConstraint(
            "length(trim(content)) > 0",
            name="ck_posts_content_not_blank",
        ),
        # ck_posts_created_at_format: дата публикации в формате ISO-8601 UTC
        CheckConstraint(
            "length(created_at) = 20 AND created_at LIKE '____-__-__T__:__:__Z'",
            name="ck_posts_created_at_format",
        ),
        # ck_posts_updated_at_format: NULL или дата редактирования в формате ISO-8601 UTC
        CheckConstraint(
            "updated_at IS NULL OR "
            "(length(updated_at) = 20 AND updated_at LIKE '____-__-__T__:__:__Z')",
            name="ck_posts_updated_at_format",
        ),
        # ck_posts_chronology: дата редактирования не раньше даты публикации
        CheckConstraint(
            "updated_at IS NULL OR updated_at >= created_at",
            name="ck_posts_chronology",
        ),
        # Индексы для хронологической ленты темы, веток ответов и профиля автора
        Index("idx_posts_topic_chronological", "topic_id", asc("created_at"), asc("id")),
        Index("idx_posts_reply_to_id", "reply_to_id"),
        Index("idx_posts_user_id", "user_id"),
        {"sqlite_autoincrement": True, "sqlite_strict": True},
    )

    # --- Поля таблицы ---
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    topic_id: Mapped[int] = mapped_column(Integer, nullable=False)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reply_to_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        ISOUTCDateTime,
        nullable=False,
        default=utcnow_iso,
        server_default=text("(strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))"),
    )
    updated_at: Mapped[datetime | None] = mapped_column(ISOUTCDateTime, nullable=True)

    # --- Отношения (ORM) ---
    topic: Mapped["Topic"] = relationship(
        back_populates="posts",
        foreign_keys=[topic_id],
    )
    author: Mapped["User | None"] = relationship(
        back_populates="posts",
        foreign_keys=[user_id],
    )
    reply_to: Mapped["Post | None"] = relationship(
        "Post",
        primaryjoin=lambda: and_(
            Post.reply_to_id == Post.id,
            Post.topic_id == Post.topic_id,
        ),
        foreign_keys=lambda: [Post.reply_to_id, Post.topic_id],
        remote_side=lambda: [Post.id, Post.topic_id],
        back_populates="replies",
        overlaps="topic,posts",
        passive_deletes="all",
    )
    replies: Mapped[list["Post"]] = relationship(
        "Post",
        primaryjoin=lambda: and_(
            Post.reply_to_id == Post.id,
            Post.topic_id == Post.topic_id,
        ),
        foreign_keys=lambda: [Post.reply_to_id, Post.topic_id],
        back_populates="reply_to",
        overlaps="topic,posts,reply_to",
        passive_deletes="all",
    )
