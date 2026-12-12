from datetime import datetime, timedelta, timezone
from flask import Blueprint, render_template, redirect, url_for, request, flash, abort
from flask_login import login_required, current_user
from extensions import db
from models import (Complaint, Evidence, OfficerAssignment, InvestigationUpdate,
                    Notification, AuditLog, BlockchainTransaction)
from services.notification_service import notify
from services.complaint_service import audit_hash
from services.blockchain_service import load_contract, send_contract_transaction, BlockchainUnavailableError, safe_timestamp
from flask import current_app

police_bp = Blueprint("police", __name__, url_prefix="/police")


def officer_required():
    if not current_user.is_authenticated or current_user.normalized_role != "police":
        abort(403)


def _assigned_complaints():
    assignments = OfficerAssignment.query.filter_by(officer_id=current_user.id, active=True).all()
    return [assignment.complaint for assignment in assignments]


def _overdue_complaints(complaints):
    cutoff = datetime.now(timezone.utc) - timedelta(hours=current_app.config["ESCALATION_HOURS"])
    active_statuses = ("Submitted", "Under Review", "Assigned", "Investigation in Progress")
    overdue = []
    for complaint in complaints:
        created_at = complaint.created_at
        if created_at and created_at.replace(tzinfo=timezone.utc) < cutoff:
            if complaint.status in active_statuses:
                overdue.append(complaint)
    return overdue


def _record_investigation_update(complaint, status, note, actions):
    update = InvestigationUpdate(complaint_id=complaint.id, officer_id=current_user.id,
                                 status=status, note=note, actions_taken=actions)
    db.session.add(update)
    complaint.status = status
    if status in ("Resolved", "Closed"):
        complaint.resolved_at = db.func.now()
    notify(complaint.citizen_id, f"Complaint {status}",
           f"Your complaint {complaint.reference} was updated to {status}.", complaint.id)
    db.session.add(AuditLog(actor_id=current_user.id, action="STATUS_UPDATED",
                            record_type="Complaint", record_id=complaint.reference,
                            details=f"Status changed to {status}", ip_address=request.remote_addr,
                            event_hash=audit_hash("STATUS_UPDATED", "Complaint",
                                                  complaint.reference, f"{status}|{note}")))
    db.session.commit()
    event_hash = audit_hash("STATUS_UPDATED", "Complaint",
                            complaint.reference, f"{status}|{note}")
    try:
        web3, contract = load_contract(current_app)
        tx_hash, receipt = send_contract_transaction(
            current_app,
            lambda: contract.functions.registerAuditEvent(
                complaint.reference,
                bytes.fromhex(event_hash),
            ),
        )
        db.session.add(BlockchainTransaction(
            complaint_id=complaint.id,
            transaction_type="Investigation Audit",
            tx_hash=tx_hash,
            event_hash=event_hash,
            block_number=receipt.blockNumber,
            timestamp=safe_timestamp(receipt, web3),
            success=True,
        ))
    except (BlockchainUnavailableError, RuntimeError, ValueError) as exc:
        db.session.add(BlockchainTransaction(
            complaint_id=complaint.id,
            transaction_type="Investigation Audit",
            event_hash=event_hash,
            success=False,
            error=str(exc),
        ))
    db.session.commit()


@police_bp.route("/dashboard")
@login_required
def dashboard():
    officer_required()
    complaints = _assigned_complaints()
    new_count = sum(c.status in ("Submitted", "Assigned") for c in complaints)
    pending = sum(c.status == "Under Review" for c in complaints)
    active = sum(c.status == "Investigation in Progress" for c in complaints)
    resolved = sum(c.status in ("Resolved", "Closed") for c in complaints)
    overdue = _overdue_complaints(complaints)
    unread = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
    return render_template("police/dashboard.html", complaints=complaints,
                           total_assigned=len(complaints), new_count=new_count, pending=pending,
                           active=active, resolved=resolved, overdue_count=len(overdue),
                           unread=unread)


@police_bp.route("/complaints")
@login_required
def complaints():
    officer_required()
    return render_template("police/complaints.html", complaints=_assigned_complaints(),
                           page_heading="Assigned Complaints")


@police_bp.route("/new-complaints")
@login_required
def new_complaints():
    officer_required()
    items = [c for c in _assigned_complaints() if c.status in ("Submitted", "Assigned")]
    return render_template("police/complaints.html", complaints=items,
                           page_heading="New Complaints Awaiting Acknowledgement")


@police_bp.route("/investigation-workspace")
@login_required
def investigation_workspace():
    officer_required()
    items = [c for c in _assigned_complaints()
             if c.status in ("Under Review", "Investigation in Progress")]
    return render_template("police/complaints.html", complaints=items,
                           page_heading="Investigation Workspace")


@police_bp.route("/status-updates")
@login_required
def status_updates():
    officer_required()
    items = [c for c in _assigned_complaints()
             if c.status not in ("Resolved", "Closed", "Rejected")]
    return render_template("police/complaints.html", complaints=items,
                           page_heading="Cases Requiring a Status Update")


@police_bp.route("/overdue")
@login_required
def overdue_cases():
    officer_required()
    return render_template("police/complaints.html",
                           complaints=_overdue_complaints(_assigned_complaints()),
                           page_heading="Overdue Assigned Cases")


@police_bp.route("/evidence")
@login_required
def evidence_review():
    officer_required()
    complaints = _assigned_complaints()
    evidence = [item for complaint in complaints for item in complaint.evidence]
    return render_template("police/evidence_review.html", evidence=evidence)


@police_bp.route("/reports")
@login_required
def reports():
    officer_required()
    updates = InvestigationUpdate.query.filter_by(officer_id=current_user.id).order_by(
        InvestigationUpdate.created_at.desc()
    ).all()
    return render_template("police/reports.html", updates=updates)


@police_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    officer_required()
    if request.method == "POST":
        current_user.name = request.form.get("name", "").strip() or current_user.name
        current_user.phone = request.form.get("phone", "").strip()
        current_user.language = request.form.get("language", "en")
        db.session.commit()
        flash("Profile updated.", "success")
    return render_template("police/profile.html")


@police_bp.route("/complaints/<int:complaint_id>", methods=["GET", "POST"])
@login_required
def complaint_detail(complaint_id):
    officer_required()
    complaint = Complaint.query.get_or_404(complaint_id)
    assignment = OfficerAssignment.query.filter_by(
        complaint_id=complaint.id, officer_id=current_user.id, active=True
    ).first()
    if not assignment:
        abort(403)
    if request.method == "POST":
        status = request.form.get("status", "").strip()
        note = request.form.get("note", "").strip()
        actions = request.form.get("actions_taken", "").strip()
        allowed_statuses = ("Submitted", "Under Review", "Assigned", "Investigation in Progress",
                            "Resolved", "Closed", "Rejected")
        if status not in allowed_statuses or len(note) < 3:
            flash("Choose a valid status and add an investigation note.", "danger")
            return render_template("police/complaint_detail.html", complaint=complaint), 400
        _record_investigation_update(complaint, status, note, actions)
        flash("Investigation update saved.", "success")
        return redirect(url_for("police.complaint_detail", complaint_id=complaint.id))
    return render_template("police/complaint_detail.html", complaint=complaint)


@police_bp.route("/complaints/<int:complaint_id>/acknowledge", methods=["POST"])
@login_required
def acknowledge(complaint_id):
    officer_required()
    complaint = Complaint.query.get_or_404(complaint_id)
    assignment = OfficerAssignment.query.filter_by(
        complaint_id=complaint.id, officer_id=current_user.id, active=True
    ).first()
    if not assignment:
        abort(403)
    if complaint.status in ("Submitted", "Assigned"):
        _record_investigation_update(
            complaint, "Under Review", "Assigned case acknowledged by the officer.", ""
        )
        flash("Case acknowledged and moved to Under Review.", "success")
    else:
        flash("This case has already been acknowledged or completed.", "info")
    return redirect(url_for("police.complaint_detail", complaint_id=complaint.id))


@police_bp.route("/complaints/<int:complaint_id>/request-information", methods=["POST"])
@login_required
def request_information(complaint_id):
    officer_required()
    complaint = Complaint.query.get_or_404(complaint_id)
    assignment = OfficerAssignment.query.filter_by(
        complaint_id=complaint.id, officer_id=current_user.id, active=True
    ).first()
    if not assignment:
        abort(403)
    message = request.form.get("message", "").strip()
    if len(message) < 3:
        flash("Provide a clear request for additional information.", "danger")
        return redirect(url_for("police.complaint_detail", complaint_id=complaint.id))
    notify(complaint.citizen_id, "Additional information requested",
           f"Additional information is requested for {complaint.reference}: {message}",
           complaint.id)
    db.session.add(AuditLog(actor_id=current_user.id, action="INFORMATION_REQUESTED",
                            record_type="Complaint", record_id=complaint.reference,
                            details=message, ip_address=request.remote_addr,
                            event_hash=audit_hash("INFORMATION_REQUESTED", "Complaint",
                                                  complaint.reference, message)))
    db.session.commit()
    flash("Information request sent to the complainant.", "success")
    return redirect(url_for("police.complaint_detail", complaint_id=complaint.id))


@police_bp.route("/notifications")
@login_required
def notifications():
    officer_required()
    items = Notification.query.filter_by(user_id=current_user.id).order_by(Notification.created_at.desc()).all()
    for item in items:
        item.is_read = True
    db.session.commit()
    return render_template("police/notifications.html", notifications=items)
