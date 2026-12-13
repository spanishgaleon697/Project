import argparse
import os
import sys
from pathlib import Path

# Добавляем корень приложения (src/) в sys.path для запуска скрипта напрямую из папки seeds/
SRC_DIR = Path(__file__).resolve().parent.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from sqlalchemy import select
from werkzeug.security import generate_password_hash

from app import create_app
from models import User, db
from routes.auth_common import validate_password


def set_password_for_all_users(password: str, exclude_admins: bool = False) -> int:
    """Устанавливает единый пароль всем пользователям в БД."""
    pwd_error = validate_password(password)
    if pwd_error:
        raise ValueError(pwd_error)

    password_hash = generate_password_hash(password)

    app = create_app()
    with app.app_context():
        stmt = select(User)
        if exclude_admins:
            stmt = stmt.where(User.role != "admin")

        users = db.session.scalars(stmt).all()
        if not users:
            print("[INFO] Подходящие пользователи в базе данных не найдены.")
            return 0

        for user in users:
            user.password_hash = password_hash

        db.session.commit()
        print(f"[OK] Новый пароль успешно установлен для {len(users)} пользователей.")
        return len(users)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Скрипт установки единого пароля всем пользователям форума."
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("DEFAULT_USER_PASSWORD", "password123"),
        help="Новый пароль для всех пользователей, минимум 8 символов (по умолчанию: env DEFAULT_USER_PASSWORD или 'password123')",
    )
    parser.add_argument(
        "--exclude-admins",
        action="store_true",
        help="Не менять пароль учетным записям с ролью 'admin'",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    try:
        set_password_for_all_users(
            password=args.password,
            exclude_admins=args.exclude_admins,
        )
    except Exception as err:
        print(f"[ERROR] {err}", file=sys.stderr)
        sys.exit(1)
