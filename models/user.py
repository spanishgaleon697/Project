import hashlib
import hmac
from datetime import datetime
from typing import TYPE_CHECKING

from flask import current_app
from flask_login import UserMixin
from sqlalchemy import (
    CheckConstraint,
    Integer,
    PrimaryKeyConstraint,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import ISOUTCDateTime, db, utcnow_iso

if TYPE_CHECKING:
    from .post import Post
    from .topic import Topic
    from .topic_moderator import TopicModerator


class User(UserMixin, db.Model):
    """Учетные записи пользователей и их глобальная роль ('user' или 'admin')."""

    __tablename__ = "users"
    __table_args__ = (
        # pk_users: автоинкрементный первичный ключ пользователя
        PrimaryKeyConstraint("id", name="pk_users"),
        # uq_users_username: уникальность логина (без учета регистра через COLLATE NOCASE)
        UniqueConstraint("username", name="uq_users_username"),
        # uq_users_email: уникальность email (без учета регистра через COLLATE NOCASE)
        UniqueConstraint("email", name="uq_users_email"),
        # ck_users_username_not_blank: минимум 3 непробельных символа в логине
        CheckConstraint(
            "length(trim(username)) >= 3",
            name="ck_users_username_not_blank",
        ),
        # ck_users_email_format: базовая проверка формата email без пробелов и лишних '@'
        CheckConstraint(
            "length(trim(email)) >= 5 "
            "AND email LIKE '%_@_%._%' "
            "AND email NOT LIKE '% %' "
            "AND email NOT LIKE '%@%@%'",
            name="ck_users_email_format",
        ),
        # ck_users_password_hash_not_blank: запрет пустого хэша пароля
        CheckConstraint(
            "length(trim(password_hash)) > 0",
            name="ck_users_password_hash_not_blank",
        ),
        # ck_users_role: допустимы только роли 'user' и 'admin'
        CheckConstraint(
            "role IN ('user', 'admin')",
            name="ck_users_role",
        ),
        # ck_users_created_at_format: дата регистрации строго в формате ISO-8601 UTC
        CheckConstraint(
            "length(created_at) = 20 AND created_at LIKE '____-__-__T__:__:__Z'",
            name="ck_users_created_at_format",
        ),
        {"sqlite_autoincrement": True, "sqlite_strict": True},
    )

    # --- Поля таблицы ---
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(Text(collation="NOCASE"), nullable=False)
    email: Mapped[str] = mapped_column(Text(collation="NOCASE"), nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="user",
        server_default=text("'user'"),
    )
    created_at: Mapped[datetime] = mapped_column(
        ISOUTCDateTime,
        nullable=False,
        default=utcnow_iso,
        server_default=text("(strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))"),
    )

    # --- Отношения (ORM) ---
    topics: Mapped[list["Topic"]] = relationship(
        back_populates="author",
        passive_deletes=True,
    )
    posts: Mapped[list["Post"]] = relationship(
        back_populates="author",
        passive_deletes=True,
    )
    moderated_topics: Mapped[list["TopicModerator"]] = relationship(
        back_populates="user",
        foreign_keys="TopicModerator.user_id",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    assigned_moderators: Mapped[list["TopicModerator"]] = relationship(
        back_populates="assigner",
        foreign_keys="TopicModerator.assigned_by",
        passive_deletes=True,
    )

    @property
    def session_signature(self) -> str:
        """Односторонний HMAC-отпечаток текущего пароля без раскрытия password_hash."""
        digest = hmac.new(
            key=current_app.config["SECRET_KEY"].encode("utf-8"),
            msg=self.password_hash.encode("utf-8"),
            digestmod=hashlib.sha256,
        ).hexdigest()
        return digest[:16]

    def get_id(self) -> str:
        """Идентификатор для Flask-Login: '<id>:<hmac_отпечаток>' для автосброса кук при смене пароля."""
        return f"{self.id}:{self.session_signature}"

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "username": self.username,
            "email": self.email,
            "role": self.role,
            "created_at": self.created_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
