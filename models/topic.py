from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    Integer,
    PrimaryKeyConstraint,
    Text,
    desc,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import ISOUTCDateTime, db, utcnow_iso

if TYPE_CHECKING:
    from .post import Post
    from .topic_moderator import TopicModerator
    from .user import User


class Topic(db.Model):
    """Темы (топики) обсуждений для главной ленты форума."""

    __tablename__ = "topics"
    __table_args__ = (
        # pk_topics: автоинкрементный первичный ключ темы
        PrimaryKeyConstraint("id", name="pk_topics"),
        # fk_topics_user: при удалении автора тема остается с user_id = NULL
        ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_topics_user",
            ondelete="SET NULL",
        ),
        # ck_topics_title_not_blank: запрет пустого заголовка темы
        CheckConstraint(
            "length(trim(title)) > 0",
            name="ck_topics_title_not_blank",
        ),
        # ck_topics_locked_at_format: NULL или дата блокировки в формате ISO-8601 UTC
        CheckConstraint(
            "locked_at IS NULL OR "
            "(length(locked_at) = 20 AND locked_at LIKE '____-__-__T__:__:__Z')",
            name="ck_topics_locked_at_format",
        ),
        # ck_topics_locked_chronology: тема не может быть закрыта раньше создания
        CheckConstraint(
            "locked_at IS NULL OR locked_at >= created_at",
            name="ck_topics_locked_chronology",
        ),
        # ck_topics_created_at_format: дата создания строго в формате ISO-8601 UTC
        CheckConstraint(
            "length(created_at) = 20 AND created_at LIKE '____-__-__T__:__:__Z'",
            name="ck_topics_created_at_format",
        ),
        # ck_topics_last_post_at_format: дата последнего ответа в формате ISO-8601 UTC
        CheckConstraint(
            "length(last_post_at) = 20 AND last_post_at LIKE '____-__-__T__:__:__Z'",
            name="ck_topics_last_post_at_format",
        ),
        # ck_topics_chronology: дата последнего ответа не раньше создания темы
        CheckConstraint(
            "last_post_at >= created_at",
            name="ck_topics_chronology",
        ),
        # Индексы для главной ленты и профиля автора
        Index("idx_topics_feed", desc("last_post_at")),
        Index("idx_topics_user_id", "user_id"),
        {"sqlite_autoincrement": True, "sqlite_strict": True},
    )

    # --- Поля таблицы ---
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    locked_at: Mapped[datetime | None] = mapped_column(ISOUTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        ISOUTCDateTime,
        nullable=False,
        default=utcnow_iso,
        server_default=text("(strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))"),
    )
    last_post_at: Mapped[datetime] = mapped_column(
        ISOUTCDateTime,
        nullable=False,
        default=utcnow_iso,
        server_default=text("(strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))"),
    )

    # --- Отношения (ORM) ---
    author: Mapped["User | None"] = relationship(
        back_populates="topics",
        foreign_keys=[user_id],
    )
    posts: Mapped[list["Post"]] = relationship(
        back_populates="topic",
        foreign_keys="Post.topic_id",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    moderators: Mapped[list["TopicModerator"]] = relationship(
        back_populates="topic",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
