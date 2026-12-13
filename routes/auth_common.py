from urllib.parse import urljoin, urlparse

from flask import Response, current_app, request, session
from flask_login import logout_user
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy.exc import IntegrityError

from models import User, db

MIN_PASSWORD_LENGTH = 8
PASSWORD_RESET_SALT = "forum-password-reset-v1"


def get_str(data: dict, key: str) -> str:
    val = data.get(key)
    return val.strip() if isinstance(val, str) else ""


def is_safe_url(target: str) -> bool:
    if not target:
        return False
    ref_url = urlparse(request.host_url)
    test_url = urlparse(urljoin(request.host_url, target))
    return test_url.scheme in ("http", "https") and ref_url.netloc == test_url.netloc


def _get_reset_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(
        secret_key=current_app.config["SECRET_KEY"],
        salt=PASSWORD_RESET_SALT,
    )


def generate_reset_token(user: User) -> str:
    """Генерирует подписанный временный токен, привязанный к HMAC-отпечатку пароля."""
    serializer = _get_reset_serializer()
    return serializer.dumps({"uid": user.id, "sig": user.session_signature})


def verify_reset_token(token: str) -> User | None:
    """Проверяет подпись, срок действия и одноразовость токена сброса пароля."""
    serializer = _get_reset_serializer()
    max_age = current_app.config.get("PASSWORD_RESET_MAX_AGE", 1800)
    try:
        payload = serializer.loads(token, max_age=max_age)
    except (SignatureExpired, BadSignature):
        return None

    if not isinstance(payload, dict):
        return None

    uid = payload.get("uid")
    sig = payload.get("sig")
    if not isinstance(uid, int) or not isinstance(sig, str):
        return None

    user = db.session.get(User, uid)
    # Если пароль уже менялся после выпуска токена — повторное использование блокируется
    if user is None or user.session_signature != sig:
        return None

    return user


def validate_password(password: str) -> str | None:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        return f"Пароль должен содержать не менее {MIN_PASSWORD_LENGTH} символов"
    if len(password.strip()) == 0:
        return "Пароль не может состоять только из пробелов"
    return None


def parse_integrity_error(err: IntegrityError) -> str:
    msg = str(err.orig)
    if "uq_users_username" in msg:
        return "Пользователь с таким username уже существует"
    if "uq_users_email" in msg:
        return "Пользователь с таким email уже существует"
    if "ck_users_username_not_blank" in msg:
        return "Логин должен содержать минимум 3 непробельных символа"
    if "ck_users_email_format" in msg:
        return "Некорректный формат email"
    return "Ошибка целостности данных при сохранении пользователя"


def logout_and_clear_session(response: Response | None = None) -> Response | None:
    """Вызывает штатный logout_user(), полностью очищает session и удаляет remember_token."""
    logout_user()
    session.clear()

    if response is not None:
        response.delete_cookie(
            current_app.config.get("REMEMBER_COOKIE_NAME", "remember_token"),
            path=current_app.config.get("REMEMBER_COOKIE_PATH", "/"),
            domain=current_app.config.get("REMEMBER_COOKIE_DOMAIN"),
        )
    return response
