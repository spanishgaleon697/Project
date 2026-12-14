from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from models import User, db

from .auth_common import (
    generate_reset_token,
    is_safe_url,
    logout_and_clear_session,
    parse_integrity_error,
    validate_password,
    verify_reset_token,
)

auth_bp = Blueprint("auth", __name__)


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("main.index"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        password_confirm = request.form.get("password_confirm", "")

        errors: list[str] = []
        if len(username) < 3:
            errors.append("Логин должен содержать минимум 3 символа.")
        if not email:
            errors.append("Поле email обязательно.")

        pwd_error = validate_password(password)
        if pwd_error:
            errors.append(pwd_error + ".")
        elif password != password_confirm:
            errors.append("Пароли не совпадают.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template(
                "auth/register.html",
                username=username,
                email=email,
            ), 400

        user = User(
            username=username,
            email=email,
            password_hash=generate_password_hash(password),
        )
        db.session.add(user)

        try:
            db.session.commit()
        except IntegrityError as exc:
            db.session.rollback()
            flash(parse_integrity_error(exc) + ".", "danger")
            return render_template(
                "auth/register.html",
                username=username,
                email=email,
            ), 409

        login_user(user, remember=True)
        flash("Регистрация успешно завершена! Добро пожаловать.", "success")
        return redirect(url_for("main.index"))

    return render_template("auth/register.html", username="", email="")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.index"))

    next_url = request.args.get("next", "")

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        remember = bool(request.form.get("remember"))
        next_url = request.form.get("next", "")

        if not username or not password:
            flash("Укажите логин и пароль.", "danger")
            return render_template(
                "auth/login.html",
                username=username,
                next_url=next_url,
            ), 400

        user = db.session.scalar(select(User).where(User.username == username))
        if user is None or not check_password_hash(user.password_hash, password):
            flash("Неверный логин или пароль.", "danger")
            return render_template(
                "auth/login.html",
                username=username,
                next_url=next_url,
            ), 401

        login_user(user, remember=remember)
        flash(f"С возвращением, {user.username}!", "success")
        if is_safe_url(next_url):
            return redirect(next_url)
        return redirect(url_for("main.index"))

    return render_template("auth/login.html", username="", next_url=next_url)


@auth_bp.post("/logout")
@login_required
def logout():
    response = redirect(url_for("main.index"))
    logout_and_clear_session(response)
    flash("Вы вышли из учетной записи.", "info")
    return response


@auth_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    email_input = current_user.email

    if request.method == "POST":
        action = request.form.get("action", "change_password").strip()

        if action == "change_email":
            new_email = request.form.get("email", "").strip()
            current_password = request.form.get("email_password", "")
            email_input = new_email

            if not new_email:
                flash("Укажите новый email.", "danger")
                return render_template("auth/profile.html", email_input=email_input), 400

            if not current_password:
                flash("Введите текущий пароль для подтверждения смены email.", "danger")
                return render_template("auth/profile.html", email_input=email_input), 400

            if not check_password_hash(current_user.password_hash, current_password):
                flash("Неверный текущий пароль.", "danger")
                return render_template("auth/profile.html", email_input=email_input), 400

            if new_email.casefold() == current_user.email.casefold():
                flash("Новый email совпадает с текущим.", "info")
                return redirect(url_for("auth.profile"))

            existing_user = db.session.scalar(
                select(User).where(User.email == new_email, User.id != current_user.id)
            )
            if existing_user is not None:
                flash("Пользователь с таким email уже существует.", "danger")
                return render_template("auth/profile.html", email_input=email_input), 409

            current_user.email = new_email
            try:
                db.session.commit()
            except IntegrityError as exc:
                db.session.rollback()
                flash(parse_integrity_error(exc) + ".", "danger")
                return render_template("auth/profile.html", email_input=email_input), 400

            flash("Email успешно обновлен.", "success")
            return redirect(url_for("auth.profile"))

        # Смена пароля
        old_password = request.form.get("old_password", "")
        new_password = request.form.get("new_password", "")
        new_password_confirm = request.form.get("new_password_confirm", "")

        if not old_password or not new_password:
            flash("Заполните текущий и новый пароль.", "danger")
            return render_template("auth/profile.html", email_input=email_input), 400

        if not check_password_hash(current_user.password_hash, old_password):
            flash("Неверный текущий пароль.", "danger")
            return render_template("auth/profile.html", email_input=email_input), 400

        if old_password == new_password:
            flash("Новый пароль должен отличаться от текущего.", "danger")
            return render_template("auth/profile.html", email_input=email_input), 400

        pwd_error = validate_password(new_password)
        if pwd_error:
            flash(pwd_error + ".", "danger")
            return render_template("auth/profile.html", email_input=email_input), 400

        if new_password != new_password_confirm:
            flash("Новые пароли не совпадают.", "danger")
            return render_template("auth/profile.html", email_input=email_input), 400

        current_user.password_hash = generate_password_hash(new_password)
        db.session.commit()

        # Перевыпускаем куку на текущем устройстве; остальные сессии автоматически разлогинятся
        login_user(current_user, remember=True)
        flash("Пароль успешно изменен. Сессии на других устройствах завершены.", "success")
        return redirect(url_for("auth.profile"))

    return render_template("auth/profile.html", email_input=email_input)


@auth_bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if current_user.is_authenticated:
        return redirect(url_for("main.index"))

    if request.method == "POST":
        email = request.form.get("email", "").strip()
        if not email:
            flash("Укажите email.", "danger")
            return render_template("auth/forgot_password.html", email=email), 400

        user = db.session.scalar(select(User).where(User.email == email))
        if user is not None:
            token = generate_reset_token(user)
            reset_url = url_for("auth.reset_password", token=token, _external=True)

            # ЗАГЛУШКА ОТПРАВКИ EMAIL (в продакшене заменить на отправку письма через SMTP)
            print(
                f"\n[PASSWORD RESET STUB] Пользователь: {user.username} ({user.email})\n"
                f"Токен: {token}\n"
                f"Ссылка для сброса: {reset_url}\n",
                flush=True,
            )
        flash(
            "Если указанный email зарегистрирован, инструкция по сбросу пароля отправлена.",
            "info",
        )
        return redirect(url_for("auth.login"))

    return render_template("auth/forgot_password.html", email="")


@auth_bp.route("/reset-password", methods=["GET", "POST"])
def reset_password():
    if current_user.is_authenticated:
        return redirect(url_for("main.index"))

    token = (
        request.args.get("token", "").strip()
        if request.method == "GET"
        else request.form.get("token", "").strip()
    )

    if not token:
        flash("Отсутствует токен сброса пароля.", "danger")
        return redirect(url_for("auth.forgot_password"))

    user = verify_reset_token(token)
    if user is None:
        flash("Ссылка для сброса пароля недействительна или устарела.", "danger")
        return redirect(url_for("auth.forgot_password"))

    if request.method == "POST":
        new_password = request.form.get("new_password", "")
        new_password_confirm = request.form.get("new_password_confirm", "")

        pwd_error = validate_password(new_password)
        if pwd_error:
            flash(pwd_error + ".", "danger")
            return render_template("auth/reset_password.html", token=token), 400

        if new_password != new_password_confirm:
            flash("Пароли не совпадают.", "danger")
            return render_template("auth/reset_password.html", token=token), 400

        user.password_hash = generate_password_hash(new_password)
        db.session.commit()

        login_user(user, remember=True)
        flash("Пароль успешно обновлен! Вы вошли в систему.", "success")
        return redirect(url_for("main.index"))

    return render_template("auth/reset_password.html", token=token)
