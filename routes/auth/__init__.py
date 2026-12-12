from datetime import timedelta, datetime, timezone
from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_user, logout_user, login_required, current_user
from extensions import db
from models import User, AuditLog
from services.complaint_service import audit_hash

auth_bp = Blueprint("auth", __name__, url_prefix="")

ROLE_DASHBOARDS = {
    "citizen": "citizen.dashboard",
    "police": "police.dashboard",
    # Keep existing databases with the former role label working.
    "officer": "police.dashboard",
    "admin": "admin.dashboard",
}


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if (current_user.is_authenticated and request.method != "POST"
            and request.args.get("switch") != "1"):
        endpoint = ROLE_DASHBOARDS.get(current_user.normalized_role)
        return redirect(url_for(endpoint) if endpoint else url_for("index"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = User.query.filter_by(email=email).first()
        if not user or not user.check_password(password) or not user.is_active:
            if user:
                user.failed_attempts = (user.failed_attempts or 0) + 1
                if user.failed_attempts >= 5:
                    user.locked_until = datetime.now(timezone.utc) + timedelta(minutes=15)
                db.session.commit()
            flash("Invalid email or password.", "danger")
            return render_template("auth/login.html"), 401
        if user.is_locked():
            flash("This account is temporarily locked.", "danger")
            return render_template("auth/login.html"), 423
        dashboard = ROLE_DASHBOARDS.get(user.normalized_role)
        if not dashboard:
            flash("This account does not have an assigned workspace.", "danger")
            return render_template("auth/login.html"), 403
        switching_accounts = current_user.is_authenticated and current_user.id != user.id
        if switching_accounts:
            db.session.add(AuditLog(
                actor_id=current_user.id,
                action="LOGOUT",
                record_type="User",
                record_id=str(current_user.id),
                details="Signed out by switching accounts",
                ip_address=request.remote_addr,
            ))
        user.failed_attempts = 0
        user.locked_until = None
        db.session.add(AuditLog(actor_id=user.id, action="LOGIN", record_type="User",
                                record_id=str(user.id), ip_address=request.remote_addr,
                                event_hash=audit_hash("LOGIN", "User", user.id, "Successful login")))
        db.session.commit()
        if switching_accounts:
            logout_user()
        login_user(user, remember=False)
        return redirect(url_for(dashboard))
    return render_template("auth/login.html")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        endpoint = ROLE_DASHBOARDS.get(current_user.normalized_role)
        return redirect(url_for(endpoint) if endpoint else url_for("index"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        if len(name) < 2 or len(password) < 10:
            flash("Enter a valid name and a password of at least 10 characters.", "danger")
            return render_template("auth/register.html"), 400
        if User.query.filter_by(email=email).first():
            flash("An account with that email already exists.", "danger")
            return render_template("auth/register.html"), 409
        user = User(name=name, email=email, phone=phone, role="citizen")
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        login_user(user)
        flash("Registration successful.", "success")
        return redirect(url_for("citizen.dashboard"))
    return render_template("auth/register.html")


@auth_bp.route("/logout")
@login_required
def logout():
    db.session.add(AuditLog(actor_id=current_user.id, action="LOGOUT", record_type="User",
                            record_id=str(current_user.id), ip_address=request.remote_addr))
    db.session.commit()
    logout_user()
    flash("You have been logged out.", "success")
    return redirect(url_for("index"))
