import argparse
import os
import sys
from pathlib import Path

# Добавляем корень приложения (src/) в sys.path для запуска скрипта напрямую из папки seeds/
SRC_DIR = Path(__file__).resolve().parent.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash

from app import create_app
from models import User, db
from routes.auth_common import validate_password


def seed_admin(
    username: str,
    email: str,
    password: str,
    update_existing: bool = False,
) -> None:
    """Создает администратора или повышает существующего пользователя до роли 'admin'."""
    username = username.strip()
    email = email.strip()

    if len(username) < 3:
        raise ValueError("Логин администратора должен содержать минимум 3 непробельных символа.")
    if not email or "@" not in email:
        raise ValueError("Укажите корректный email администратора.")

    pwd_error = validate_password(password)
    if pwd_error:
        raise ValueError(pwd_error)

    app = create_app()
    with app.app_context():
        user_by_name = db.session.scalar(
            select(User).where(User.username == username)
        )
        user_by_email = db.session.scalar(
            select(User).where(User.email == email)
        )

        if user_by_name and user_by_email and user_by_name.id != user_by_email.id:
            raise ValueError(
                f"Конфликт: логин '{username}' и email '{email}' принадлежат разным пользователям."
            )

        existing = user_by_name or user_by_email
        if existing is not None:
            if existing.role == "admin" and not update_existing:
                print(
                    f"[INFO] Администратор '{existing.username}' ({existing.email}) уже существует. "
                    "Используйте --update для обновления данных."
                )
                return

            existing.username = username
            existing.email = email
            existing.role = "admin"
            if update_existing:
                existing.password_hash = generate_password_hash(password)

            try:
                db.session.commit()
            except IntegrityError as exc:
                db.session.rollback()
                raise RuntimeError(f"Ошибка целостности БД при обновлении: {exc.orig}") from exc

            action = "обновлен" if update_existing else "повышен до администратора"
            print(f"[OK] Пользователь '{existing.username}' ({existing.email}) {action}.")
            return

        admin = User(
            username=username,
            email=email,
            password_hash=generate_password_hash(password),
            role="admin",
        )
        db.session.add(admin)
        try:
            db.session.commit()
        except IntegrityError as exc:
            db.session.rollback()
            raise RuntimeError(f"Ошибка целостности БД при создании: {exc.orig}") from exc

        print(f"[OK] Администратор '{admin.username}' ({admin.email}) успешно создан (ID={admin.id}).")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Скрипт засевания (seed) учетной записи администратора форума."
    )
    parser.add_argument(
        "--username",
        default=os.environ.get("ADMIN_USERNAME", "admin"),
        help="Логин администратора (по умолчанию: env ADMIN_USERNAME или 'admin')",
    )
    parser.add_argument(
        "--email",
        default=os.environ.get("ADMIN_EMAIL", "admin@example.com"),
        help="Email администратора (по умолчанию: env ADMIN_EMAIL или 'admin@example.com')",
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("ADMIN_PASSWORD", "admin12345"),
        help="Пароль администратора, минимум 8 символов (по умолчанию: env ADMIN_PASSWORD или 'admin12345')",
    )
    parser.add_argument(
        "--update",
        action="store_true",
        help="Обновить пароль, логин и email, если пользователь уже существует",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    try:
        seed_admin(
            username=args.username,
            email=args.email,
            password=args.password,
            update_existing=args.update,
        )
    except Exception as err:
        print(f"[ERROR] {err}", file=sys.stderr)
        sys.exit(1)
