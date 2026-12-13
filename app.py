import os
from sqlite3 import Connection as SQLite3Connection

from flask import Flask, flash, jsonify, redirect, request, url_for
from flask_login import LoginManager
from sqlalchemy import event
from sqlalchemy.engine import Engine

from models import User, db
from routes import admin_users_bp, auth_bp, main_bp, search_bp, topics_bp
from services.permissions import can_moderate_topic

login_manager = LoginManager()
login_manager.login_view = "auth.login"
login_manager.login_message = "Пожалуйста, войдите в систему для доступа к этой странице."
login_manager.login_message_category = "warning"


@login_manager.user_loader
def load_user(user_id: str) -> User | None:
    """Загружает пользователя из БД и сверяет HMAC-отпечаток текущего пароля."""
    raw_id, sep, sig = user_id.partition(":")
    if not sep or not raw_id.isdigit():
        return None

    user = db.session.get(User, int(raw_id))
    if user is None or user.session_signature != sig:
        return None

    return user


@login_manager.unauthorized_handler
def unauthorized():
    """Для JSON API возвращаем 401, для обычных страниц — редирект на форму входа."""
    if request.path.startswith("/api/"):
        return jsonify({"error": "Требуется аутентификация"}), 401
    if login_manager.login_message:
        flash(login_manager.login_message, login_manager.login_message_category)
    return redirect(url_for("auth.login", next=request.path))


@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record) -> None:
    if isinstance(dbapi_connection, SQLite3Connection):
        dbapi_connection.create_function(
            "unicode_lower",
            1,
            lambda s: s.casefold() if isinstance(s, str) else s,
        )
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys = ON;")
        cursor.execute("PRAGMA journal_mode = WAL;")
        cursor.execute("PRAGMA synchronous = NORMAL;")
        cursor.close()


def create_app() -> Flask:
    app = Flask(__name__)

    # Обязательный ключ для криптографической подписи Signed Cookie и токенов сброса пароля
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-change-me-in-production")
    app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get(
        "DATABASE_URL", "sqlite:///forum.db"
    )
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    # Настройки безопасности Signed Cookie
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = os.environ.get("COOKIE_SECURE", "0") == "1"
    app.config["REMEMBER_COOKIE_HTTPONLY"] = True
    app.config["REMEMBER_COOKIE_SAMESITE"] = "Lax"
    app.config["REMEMBER_COOKIE_SECURE"] = app.config["SESSION_COOKIE_SECURE"]
    app.config["PASSWORD_RESET_MAX_AGE"] = 1800  # 30 минут

    @app.context_processor
    def inject_endpoints():
        return {
            "view_functions": app.view_functions,
            "can_moderate_topic": can_moderate_topic,
        }
    db.init_app(app)
    login_manager.init_app(app)

    app.register_blueprint(main_bp)
    app.register_blueprint(search_bp)
    app.register_blueprint(topics_bp)
    app.register_blueprint(admin_users_bp)
    app.register_blueprint(auth_bp)

    with app.app_context():
        db.create_all()

    return app


if __name__ == "__main__":
    app = create_app()
    app.run(debug=True)
