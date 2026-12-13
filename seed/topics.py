import sys
from datetime import timedelta
from pathlib import Path

# Добавляем корневую папку проекта (src/) в sys.path для корректного импорта app и models
SRC_DIR = Path(__file__).resolve().parent.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from sqlalchemy import select
from werkzeug.security import generate_password_hash

from app import create_app
from models import Post, Topic, User, db, utcnow_iso


def seed_topics(count: int = 35) -> None:
    app = create_app()

    with app.app_context():
        # 1. Находим существующего пользователя или создаем тестового автора
        author = db.session.scalar(select(User).where(User.username == "seed_user"))
        if author is None:
            author = User(
                username="seed_user",
                email="seed_user@example.com",
                password_hash=generate_password_hash("password123"),
                role="user",
            )
            db.session.add(author)
            db.session.flush()

        # 2. Генерируем темы с разным временем создания и последнего ответа
        base_time = utcnow_iso() - timedelta(hours=count)

        for i in range(1, count + 1):
            created_at = base_time + timedelta(hours=i)
            # Каждую 7-ю тему делаем закрытой для наглядности
            locked_at = (created_at + timedelta(minutes=30)) if i % 7 == 0 else None

            topic = Topic(
                user_id=author.id,
                title=f"Тестовое обсуждение #{i}: проверка работы форума и пагинации",
                locked_at=locked_at,
                created_at=created_at,
                last_post_at=created_at,
            )
            db.session.add(topic)
            db.session.flush()

            # Создаем стартовое сообщение темы
            post = Post(
                topic_id=topic.id,
                user_id=author.id,
                content=f"Стартовое сообщение для тестовой темы #{i}.",
                created_at=created_at,
            )
            db.session.add(post)

        db.session.commit()
        print(f"Успешно добавлено тем: {count} (автор: {author.username}).")


if __name__ == "__main__":
    seed_topics(35)
