from sqlalchemy import exists, select

from models import Topic, TopicModerator, User, db


def can_moderate_topic(topic: Topic, user: object) -> bool:
    """Проверяет, имеет ли пользователь права модерации указанной темы."""
    if not isinstance(user, User) or not user.is_authenticated:
        return False

    if user.role == "admin" or topic.user_id == user.id:
        return True

    if topic.id is None:
        return False

    stmt = select(
        exists().where(
            TopicModerator.topic_id == topic.id,
            TopicModerator.user_id == user.id,
        )
    )
    return bool(db.session.scalar(stmt))
