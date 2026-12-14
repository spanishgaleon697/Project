from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func, or_, select

from models import User, db

admin_users_bp = Blueprint("admin_users", __name__, url_prefix="/admin")

USERS_PER_PAGE = 15
ALLOWED_ROLES = ("user", "admin")


@admin_users_bp.before_request
@login_required
def require_admin():
    if current_user.role != "admin":
        abort(403)


@admin_users_bp.get("/users")
def list_users():
    page = request.args.get("page", 1, type=int)
    if page < 1:
        page = 1

    q = request.args.get("q", "").strip()
    role_filter = request.args.get("role", "").strip()

    stmt = select(User)
    if q:
        pattern = f"%{q}%"
        stmt = stmt.where(
            or_(
                User.username.ilike(pattern),
                User.email.ilike(pattern),
            )
        )
    if role_filter in ALLOWED_ROLES:
        stmt = stmt.where(User.role == role_filter)
    else:
        role_filter = ""

    stmt = stmt.order_by(User.id.asc())

    pagination = db.paginate(
        stmt,
        page=page,
        per_page=USERS_PER_PAGE,
        error_out=False,
    )

    if pagination.pages > 0 and page > pagination.pages:
        return redirect(
            url_for(
                "admin_users.list_users",
                page=pagination.pages,
                q=q or None,
                role=role_filter or None,
            )
        )

    admins_count = db.session.scalar(
        select(func.count(User.id)).where(User.role == "admin")
    ) or 0

    return render_template(
        "admin/users.html",
        users=pagination.items,
        pagination=pagination,
        q=q,
        role_filter=role_filter,
        admins_count=admins_count,
    )


@admin_users_bp.post("/users/<int:user_id>/role")
def change_user_role(user_id: int):
    target_user = db.session.get(User, user_id)
    if target_user is None:
        abort(404)

    page = request.form.get("page", 1, type=int) or 1
    q = request.form.get("q", "").strip() or None
    role_filter = request.form.get("role_filter", "").strip() or None
    new_role = request.form.get("role", "").strip()

    if new_role not in ALLOWED_ROLES:
        flash("Указана недопустимая роль пользователя.", "danger")
        return redirect(
            url_for("admin_users.list_users", page=page, q=q, role=role_filter)
        )

    if target_user.role == new_role:
        flash(f"У пользователя {target_user.username} уже установлена эта роль.", "info")
        return redirect(
            url_for("admin_users.list_users", page=page, q=q, role=role_filter)
        )

    if target_user.id == current_user.id and new_role != "admin":
        flash("Нельзя снять права администратора с собственной учетной записи.", "warning")
        return redirect(
            url_for("admin_users.list_users", page=page, q=q, role=role_filter)
        )

    if target_user.role == "admin" and new_role != "admin":
        admins_count = db.session.scalar(
            select(func.count(User.id)).where(User.role == "admin")
        ) or 0
        if admins_count <= 1:
            flash("Нельзя понизить последнего администратора в системе.", "danger")
            return redirect(
                url_for("admin_users.list_users", page=page, q=q, role=role_filter)
            )

    target_user.role = new_role
    db.session.commit()

    role_label = "Администратор" if new_role == "admin" else "Пользователь"
    flash(
        f"Роль пользователя {target_user.username} изменена на «{role_label}».",
        "success",
    )
    return redirect(
        url_for("admin_users.list_users", page=page, q=q, role=role_filter)
    )
