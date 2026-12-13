from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    Integer,
    PrimaryKeyConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import ISOUTCDateTime, db, utcnow_iso

if TYPE_CHECKING:
    from .topic import Topic
    from .user import User


class TopicModerator(db.Model):
    """Локальные права модераторов внутри конкретных тем (многие-ко-многим)."""

    __tablename__ = "topic_moderators"
    __table_args__ = (
        # pk_topic_moderators: составной первичный ключ (тема + пользователь)
        PrimaryKeyConstraint("topic_id", "user_id", name="pk_topic_moderators"),
        # fk_topic_moderators_topic: при удалении темы права модераторов удаляются
        ForeignKeyConstraint(
            ["topic_id"],
            ["topics.id"],
            name="fk_topic_moderators_topic",
            ondelete="CASCADE",
        ),
        # fk_topic_moderators_user: при удалении пользователя его права удаляются
        ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_topic_moderators_user",
            ondelete="CASCADE",
        ),
        # fk_topic_moderators_assigned_by: при удалении админа запись остается с NULL
        ForeignKeyConstraint(
            ["assigned_by"],
            ["users.id"],
            name="fk_topic_moderators_assigned_by",
            ondelete="SET NULL",
        ),
        # ck_topic_moderators_not_self_assigned: запрет самоназначения модератором
        CheckConstraint(
            "assigned_by IS NULL OR assigned_by <> user_id",
            name="ck_topic_moderators_not_self_assigned",
        ),
        # ck_topic_moderators_assigned_at_format: дата назначения в формате ISO-8601 UTC
        CheckConstraint(
            "length(assigned_at) = 20 AND assigned_at LIKE '____-__-__T__:__:__Z'",
            name="ck_topic_moderators_assigned_at_format",
        ),
        # Индекс для обратного поиска тем, модерируемых пользователем
        Index("idx_topic_moderators_user_id", "user_id"),
        {"sqlite_strict": True},
    )

    # --- Поля таблицы ---
    topic_id: Mapped[int] = mapped_column(Integer, nullable=False)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    assigned_by: Mapped[int | None] = mapped_column(Integer, nullable=True)
    assigned_at: Mapped[datetime] = mapped_column(
        ISOUTCDateTime,
        nullable=False,
        default=utcnow_iso,
        server_default=text("(strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))"),
    )

    # --- Отношения (ORM) ---
    topic: Mapped["Topic"] = relationship(
        back_populates="moderators",
        foreign_keys=[topic_id],
    )
    user: Mapped["User"] = relationship(
        back_populates="moderated_topics",
        foreign_keys=[user_id],
    )
    assigner: Mapped["User | None"] = relationship(
        back_populates="assigned_moderators",
        foreign_keys=[assigned_by],
    )
