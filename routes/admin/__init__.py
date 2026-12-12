import csv
from datetime import datetime, timedelta, timezone
from io import StringIO
from flask import (Blueprint, render_template, redirect, url_for, request, flash,
                   abort, current_app, Response)
from flask_login import login_required, current_user
from sqlalchemy import func
from extensions import db
from models import (User, PoliceStation, Complaint, ComplaintCategory, OfficerAssignment,
                    AuditLog, EscalationRecord, InvestigationUpdate, Notification,
                    BlockchainTransaction)
from services.notification_service import notify

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")

ACTIVE_STATUSES = ("Submitted", "Under Review", "Assigned", "Investigation in Progress")


def admin_required():
    if not current_user.is_authenticated or current_user.normalized_role != "admin":
        abort(403)


def _overdue_complaints():
    cutoff = datetime.now(timezone.utc) - timedelta(hours=current_app.config["ESCALATION_HOURS"])
    complaints = Complaint.query.filter(Complaint.status.in_(ACTIVE_STATUSES)).all()
    return [complaint for complaint in complaints
            if complaint.created_at
            and complaint.created_at.replace(tzinfo=timezone.utc) < cutoff]


@admin_bp.route("/dashboard")
@login_required
def dashboard():
    admin_required()
    overdue = _overdue_complaints()
    total_citizens = User.query.filter_by(role="citizen").count()
    total_officers = User.query.filter(User.role.in_(("police", "officer"))).count()
    total_stations = PoliceStation.query.count()
    total_complaints = Complaint.query.count()
    pending = Complaint.query.filter(Complaint.status.in_(("Submitted", "Under Review", "Assigned"))).count()
    active = Complaint.query.filter(Complaint.status == "Investigation in Progress").count()
    unassigned = Complaint.query.filter(
        ~Complaint.assignments.any(OfficerAssignment.active.is_(True))
    ).count()
    resolved = Complaint.query.filter(Complaint.status.in_(("Resolved", "Closed"))).count()
    category_rows = db.session.query(ComplaintCategory.name, func.count(Complaint.id)).join(
        Complaint, Complaint.category_id == ComplaintCategory.id
    ).group_by(ComplaintCategory.name).all()
    latest = Complaint.query.order_by(Complaint.created_at.desc()).limit(8).all()
    return render_template("admin/dashboard.html", total_citizens=total_citizens,
                           total_officers=total_officers, total_stations=total_stations,
                           total_complaints=total_complaints, pending=pending,
                           active=active, unassigned_count=unassigned,
                           resolved=resolved, overdue_count=len(overdue),
                           categories=category_rows, latest=latest)


@admin_bp.route("/citizens")
@login_required
def citizens():
    admin_required()
    users = User.query.filter_by(role="citizen").order_by(User.created_at.desc()).all()
    return render_template("admin/citizens.html", users=users)


@admin_bp.route("/users/<int:user_id>/toggle", methods=["POST"])
@login_required
def toggle_user(user_id):
    admin_required()
    user = User.query.get_or_404(user_id)
    if user.role not in ("citizen", "police", "officer"):
        abort(403)
    user.is_active = not user.is_active
    db.session.add(AuditLog(actor_id=current_user.id, action="USER_STATUS_CHANGED",
                            record_type="User", record_id=str(user.id),
                            details=f"Active={user.is_active}", ip_address=request.remote_addr))
    db.session.commit()
    flash(f"{user.role.title()} account {'activated' if user.is_active else 'deactivated'}.",
          "success")
    return redirect(url_for("admin.citizens" if user.role == "citizen" else "admin.officers"))


@admin_bp.route("/officers", methods=["GET", "POST"])
@login_required
def officers():
    admin_required()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        station_id = request.form.get("station_id", type=int)
        if len(name) < 2 or len(password) < 10 or User.query.filter_by(email=email).first():
            flash("Invalid officer details or duplicate email.", "danger")
        else:
            officer = User(name=name, email=email, role="police", station_id=station_id)
            officer.set_password(password)
            db.session.add(officer)
            db.session.commit()
            flash("Police officer account created.", "success")
    users = User.query.filter(User.role.in_(("police", "officer"))).all()
    stations = PoliceStation.query.all()
    return render_template("admin/officers.html", users=users, stations=stations)


@admin_bp.route("/stations", methods=["GET", "POST"])
@login_required
def stations():
    admin_required()
    if request.method == "POST":
        station = PoliceStation(
            name=request.form.get("name", "").strip(),
            address=request.form.get("address", "").strip(),
            contact_number=request.form.get("contact_number", "").strip(),
            latitude=request.form.get("latitude", type=float),
            longitude=request.form.get("longitude", type=float),
            is_demo=request.form.get("is_demo") == "on",
        )
        if station.name and station.address:
            db.session.add(station)
            db.session.commit()
            flash("Police station added.", "success")
    return render_template("admin/stations.html", stations=PoliceStation.query.all())


@admin_bp.route("/categories", methods=["GET", "POST"])
@login_required
def categories():
    admin_required()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if name and not ComplaintCategory.query.filter_by(name=name).first():
            db.session.add(ComplaintCategory(name=name,
                                             description=request.form.get("description", "").strip()))
            db.session.commit()
            flash("Category added.", "success")
    return render_template("admin/categories.html", categories=ComplaintCategory.query.all())


@admin_bp.route("/complaints")
@login_required
def complaints():
    admin_required()
    items = Complaint.query.order_by(Complaint.created_at.desc()).all()
    officers = User.query.filter(User.role.in_(("police", "officer")),
                                 User.is_active.is_(True)).all()
    return render_template("admin/complaints.html", complaints=items, officers=officers)


@admin_bp.route("/assignments")
@login_required
def assignments():
    admin_required()
    items = Complaint.query.order_by(Complaint.created_at.asc()).all()
    officers = User.query.filter(User.role.in_(("police", "officer")),
                                 User.is_active.is_(True)).order_by(User.name).all()
    return render_template("admin/assignments.html", complaints=items, officers=officers)


@admin_bp.route("/complaints/<int:complaint_id>/assign", methods=["POST"])
@login_required
def assign(complaint_id):
    admin_required()
    complaint = Complaint.query.get_or_404(complaint_id)
    officer_id = request.form.get("officer_id", type=int)
    officer = User.query.filter(
        User.id == officer_id,
        User.role.in_(("police", "officer")),
        User.is_active.is_(True),
    ).first()
    if not officer:
        flash("Choose an active police officer.", "danger")
        return redirect(url_for("admin.complaints"))
    for assignment in complaint.assignments:
        assignment.active = False
    db.session.add(OfficerAssignment(complaint_id=complaint.id, officer_id=officer.id,
                                     assigned_by=current_user.id))
    complaint.status = "Assigned"
    notify(officer.id, "Complaint assigned",
           f"You have been assigned complaint {complaint.reference}.", complaint.id)
    notify(complaint.citizen_id, "Officer assigned",
           f"Your complaint {complaint.reference} has been assigned to an officer.", complaint.id)
    db.session.add(AuditLog(actor_id=current_user.id, action="COMPLAINT_ASSIGNED",
                            record_type="Complaint", record_id=complaint.reference,
                            details=f"Assigned to officer {officer.id}",
                            ip_address=request.remote_addr))
    db.session.commit()
    flash(f"Complaint assigned to {officer.name}.", "success")
    destination = request.form.get("return_to")
    return redirect(url_for("admin.assignments" if destination == "assignments"
                            else "admin.complaints"))


@admin_bp.route("/monitoring")
@login_required
def monitoring():
    admin_required()
    complaints = Complaint.query.filter(Complaint.status.in_(ACTIVE_STATUSES)).order_by(
        Complaint.updated_at.desc()
    ).all()
    return render_template("admin/monitoring.html", complaints=complaints,
                           overdue_ids={item.id for item in _overdue_complaints()})


@admin_bp.route("/audit")
@login_required
def audit():
    admin_required()
    logs = AuditLog.query.order_by(AuditLog.created_at.desc()).limit(500).all()
    return render_template("admin/audit.html", logs=logs)


@admin_bp.route("/analytics")
@login_required
def analytics():
    admin_required()
    categories = db.session.query(ComplaintCategory.name, func.count(Complaint.id)).join(
        Complaint, Complaint.category_id == ComplaintCategory.id
    ).group_by(ComplaintCategory.name).all()
    stations = db.session.query(PoliceStation.name, func.count(Complaint.id)).outerjoin(
        Complaint, Complaint.station_id == PoliceStation.id
    ).group_by(PoliceStation.name).all()
    return render_template("admin/analytics.html", categories=categories, stations=stations)


@admin_bp.route("/reports")
@login_required
def reports():
    admin_required()
    statuses = db.session.query(Complaint.status, func.count(Complaint.id)).group_by(
        Complaint.status
    ).order_by(Complaint.status).all()
    categories = db.session.query(ComplaintCategory.name, func.count(Complaint.id)).outerjoin(
        Complaint, Complaint.category_id == ComplaintCategory.id
    ).group_by(ComplaintCategory.name).order_by(ComplaintCategory.name).all()
    if request.args.get("format") == "csv":
        output = StringIO()
        writer = csv.writer(output)
        writer.writerow(("Report", "Status or category", "Complaint count"))
        writer.writerows(("Status", status, count) for status, count in statuses)
        writer.writerows(("Category", category, count) for category, count in categories)
        return Response(output.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=civicshield-report.csv"})
    return render_template("admin/reports.html", statuses=statuses, categories=categories,
                           total=Complaint.query.count(), overdue_count=len(_overdue_complaints()))


@admin_bp.route("/blockchain")
@login_required
def blockchain_monitoring():
    admin_required()
    transactions = BlockchainTransaction.query.order_by(
        BlockchainTransaction.timestamp.desc()
    ).limit(500).all()
    return render_template("admin/blockchain_monitoring.html", transactions=transactions,
                           total=BlockchainTransaction.query.count(),
                           confirmed=BlockchainTransaction.query.filter_by(success=True).count(),
                           failed=BlockchainTransaction.query.filter_by(success=False).count())


@admin_bp.route("/escalations")
@login_required
def escalations():
    admin_required()
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=current_app.config["ESCALATION_HOURS"])
    overdue = Complaint.query.filter(
        Complaint.status.in_(("Submitted", "Under Review", "Assigned", "Investigation in Progress")),
        Complaint.created_at < cutoff
    ).all()
    for complaint in overdue:
        if not EscalationRecord.query.filter_by(complaint_id=complaint.id, resolved=False).first():
            db.session.add(EscalationRecord(
                complaint_id=complaint.id,
                reason=f"Complaint exceeded escalation limit",
            ))
    db.session.commit()
    records = EscalationRecord.query.filter_by(resolved=False).all()
    return render_template("admin/escalations.html", overdue=overdue, records=records)


@admin_bp.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    admin_required()
    if request.method == "POST":
        current_app.config["ESCALATION_HOURS"] = request.form.get("escalation_hours", type=int,
                                                                  default=72)
        flash("System settings updated for this running session.", "success")
    return render_template("admin/settings.html")
