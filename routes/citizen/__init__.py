from datetime import date
from flask import Blueprint, render_template, redirect, url_for, request, flash, abort, send_file, current_app
from flask_login import login_required, current_user
from werkzeug.exceptions import Forbidden
from extensions import db
from models import (Complaint, ComplaintCategory, Evidence, Notification, AuditLog,
                    InvestigationUpdate, Feedback)
from services.ai_service import classify_complaint, summarize_complaint, suggest_priority, chatbot_reply, find_duplicates
from services.complaint_service import generate_reference, canonical_complaint_hash, audit_hash
from services.evidence_service import allowed_file, save_evidence
from services.notification_service import notify
from services.blockchain_service import load_contract, send_contract_transaction, BlockchainUnavailableError, safe_timestamp
from models import BlockchainTransaction

citizen_bp = Blueprint("citizen", __name__, url_prefix="/citizen")


def citizen_required():
    if not current_user.is_authenticated or current_user.normalized_role != "citizen":
        abort(403)


@citizen_bp.route("/dashboard")
@login_required
def dashboard():
    citizen_required()
    complaints = Complaint.query.filter_by(citizen_id=current_user.id).order_by(Complaint.created_at.desc()).all()
    unread = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
    under_investigation = sum(c.status in ("Under Review", "Assigned", "Investigation in Progress")
                              for c in complaints)
    pending = sum(c.status in ("Submitted", "Under Review", "Assigned") for c in complaints)
    resolved = sum(c.status in ("Resolved", "Closed") for c in complaints)
    return render_template("citizen/dashboard.html", complaints=complaints, unread=unread,
                           total_complaints=len(complaints),
                           pending=pending, under_investigation=under_investigation,
                           resolved=resolved)


@citizen_bp.route("/complaints")
@login_required
def complaints():
    citizen_required()
    items = Complaint.query.filter_by(citizen_id=current_user.id).order_by(Complaint.created_at.desc()).all()
    return render_template("citizen/complaints.html", complaints=items)


@citizen_bp.route("/complaints/new", methods=["GET", "POST"])
@login_required
def new_complaint():
    citizen_required()
    categories = ComplaintCategory.query.filter_by(active=True).all()
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        category_id = request.form.get("category_id", type=int)
        description = request.form.get("description", "").strip()
        incident_location = request.form.get("incident_location", "").strip()
        incident_date_raw = request.form.get("incident_date")
        incident_time = request.form.get("incident_time", "").strip()
        additional_info = request.form.get("additional_info", "").strip()
        if len(title) < 5 or len(description) < 20 or not incident_location or not incident_date_raw:
            flash("Please complete all required fields with sufficient detail.", "danger")
            return render_template("citizen/submit_complaint.html", categories=categories), 400
        try:
            incident_date = date.fromisoformat(incident_date_raw)
        except ValueError:
            flash("Enter a valid incident date.", "danger")
            return render_template("citizen/submit_complaint.html", categories=categories), 400
        selected_category = ComplaintCategory.query.get(category_id)
        ai_category = classify_complaint(description)
        if not selected_category:
            selected_category = ComplaintCategory.query.filter_by(name=ai_category).first()
        complaint = Complaint(
            reference=generate_reference(),
            citizen_id=current_user.id,
            category_id=selected_category.id,
            title=title,
            description=description,
            incident_date=incident_date,
            incident_time=incident_time,
            incident_location=incident_location,
            additional_info=additional_info,
            ai_category=ai_category,
            ai_summary=summarize_complaint(description),
            priority=suggest_priority(description, ai_category),
        )
        db.session.add(complaint)
        db.session.flush()
        complaint.canonical_hash = canonical_complaint_hash(complaint)
        duplicates = find_duplicates(description, Complaint.query.filter(Complaint.id != complaint.id).all())
        notify(current_user.id, "Complaint submitted",
               f"Your complaint {complaint.reference} was submitted successfully.", complaint.id)
        db.session.add(AuditLog(actor_id=current_user.id, action="COMPLAINT_CREATED",
                                record_type="Complaint", record_id=complaint.reference,
                                details="Citizen created a complaint", ip_address=request.remote_addr,
                                event_hash=audit_hash("COMPLAINT_CREATED", "Complaint",
                                                      complaint.reference, complaint.canonical_hash)))
        db.session.commit()
        try:
            web3, contract = load_contract(current_app)
            tx_hash, receipt = send_contract_transaction(
                current_app,
                lambda: contract.functions.registerComplaint(
                    complaint.reference,
                    bytes.fromhex(complaint.canonical_hash),
                ),
            )
            db.session.add(BlockchainTransaction(
                complaint_id=complaint.id,
                transaction_type="Complaint Registration",
                tx_hash=tx_hash,
                event_hash=complaint.canonical_hash,
                block_number=receipt.blockNumber,
                timestamp=safe_timestamp(receipt, web3),
                success=True,
            ))
        except (BlockchainUnavailableError, RuntimeError, ValueError) as exc:
            db.session.add(BlockchainTransaction(
                complaint_id=complaint.id,
                transaction_type="Complaint Registration",
                event_hash=complaint.canonical_hash,
                success=False,
                error=str(exc),
            ))
        db.session.commit()
        flash(f"Complaint submitted successfully: {complaint.reference}", "success")
        return redirect(url_for("citizen.complaint_detail", complaint_id=complaint.id,
                                duplicates="1" if duplicates else "0"))
    return render_template("citizen/submit_complaint.html", categories=categories)


@citizen_bp.route("/complaints/<int:complaint_id>")
@login_required
def complaint_detail(complaint_id):
    citizen_required()
    complaint = Complaint.query.get_or_404(complaint_id)
    if complaint.citizen_id != current_user.id:
        abort(403)
    timeline = [{"status": "Submitted", "note": "Complaint submitted", "date": complaint.created_at}]
    timeline.extend([{"status": u.status, "note": u.note, "date": u.created_at} for u in complaint.updates])
    possible_duplicates = find_duplicates(complaint.description,
                                          Complaint.query.filter(Complaint.id != complaint.id,
                                                                 Complaint.citizen_id != current_user.id).all())
    return render_template("citizen/complaint_detail.html", complaint=complaint,
                           timeline=timeline, possible_duplicates=possible_duplicates)


@citizen_bp.route("/complaints/<int:complaint_id>/evidence", methods=["GET", "POST"])
@login_required
def evidence_upload(complaint_id):
    citizen_required()
    complaint = Complaint.query.get_or_404(complaint_id)
    if complaint.citizen_id != current_user.id:
        abort(403)
    if request.method == "POST":
        file = request.files.get("file")
        if not file or not file.filename:
            flash("Select a file to upload.", "danger")
            return redirect(url_for("citizen.evidence_upload", complaint_id=complaint.id))
        if not allowed_file(file.filename, file.mimetype):
            flash("Unsupported file type.", "danger")
            return redirect(url_for("citizen.evidence_upload", complaint_id=complaint.id))
        original_name, stored_name, digest, size = save_evidence(file, current_app.config["UPLOAD_FOLDER"])
        evidence = Evidence(complaint_id=complaint.id, original_name=original_name,
                            stored_name=stored_name, mime_type=file.mimetype,
                            size_bytes=size, sha256=digest, uploaded_by=current_user.id)
        db.session.add(evidence)
        db.session.commit()
        try:
            web3, contract = load_contract(current_app)
            tx_hash, receipt = send_contract_transaction(
                current_app,
                lambda: contract.functions.registerEvidence(evidence.id, bytes.fromhex(digest)),
            )
            db.session.add(BlockchainTransaction(
                complaint_id=complaint.id,
                evidence_id=evidence.id,
                transaction_type="Evidence Registration",
                tx_hash=tx_hash,
                event_hash=digest,
                block_number=receipt.blockNumber,
                timestamp=safe_timestamp(receipt, web3),
                success=True,
            ))
        except (BlockchainUnavailableError, RuntimeError, ValueError) as exc:
            db.session.add(BlockchainTransaction(
                complaint_id=complaint.id,
                evidence_id=evidence.id,
                transaction_type="Evidence Registration",
                event_hash=digest,
                success=False,
                error=str(exc),
            ))
        db.session.commit()
        flash("Evidence uploaded and SHA-256 integrity hash calculated.", "success")
    return render_template("citizen/evidence.html", complaint=complaint)


@citizen_bp.route("/evidence/<int:evidence_id>")
@login_required
def download_evidence(evidence_id):
    evidence = Evidence.query.get_or_404(evidence_id)
    if current_user.role == "citizen" and evidence.complaint.citizen_id != current_user.id:
        abort(403)
    if current_user.role in ("police", "officer"):
        assigned = any(a.officer_id == current_user.id and a.active for a in evidence.complaint.assignments)
        if not assigned:
            abort(403)
    elif current_user.role not in ("citizen", "admin"):
        abort(403)
    from flask import current_app, send_from_directory
    db.session.add(AuditLog(actor_id=current_user.id, action="EVIDENCE_ACCESS",
                            record_type="Evidence", record_id=str(evidence.id),
                            ip_address=request.remote_addr))
    db.session.commit()
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], evidence.stored_name,
                               as_attachment=True, download_name=evidence.original_name)


@citizen_bp.route("/notifications")
@login_required
def notifications():
    citizen_required()
    items = Notification.query.filter_by(user_id=current_user.id).order_by(Notification.created_at.desc()).all()
    for item in items:
        item.is_read = True
    db.session.commit()
    return render_template("citizen/notifications.html", notifications=items)


@citizen_bp.route("/assistant", methods=["GET", "POST"])
@login_required
def assistant():
    citizen_required()
    reply = None
    message = ""
    if request.method == "POST":
        message = request.form.get("message", "").strip()
        reply = chatbot_reply(message)
    return render_template("citizen/assistant.html", reply=reply, message=message)


@citizen_bp.route("/complaints/<int:complaint_id>/feedback", methods=["POST"])
@login_required
def feedback(complaint_id):
    citizen_required()
    complaint = Complaint.query.get_or_404(complaint_id)
    if complaint.citizen_id != current_user.id or complaint.status not in ("Resolved", "Closed"):
        abort(403)
    rating = request.form.get("rating", type=int)
    if rating not in range(1, 6):
        flash("Choose a rating from 1 to 5.", "danger")
        return redirect(url_for("citizen.complaint_detail", complaint_id=complaint.id))
    entry = Feedback.query.filter_by(complaint_id=complaint.id).first()
    if entry:
        entry.rating = rating
        entry.comments = request.form.get("comments", "").strip()
    else:
        db.session.add(Feedback(complaint_id=complaint.id, citizen_id=current_user.id,
                                rating=rating, comments=request.form.get("comments", "").strip()))
    db.session.commit()
    flash("Thank you for your feedback.", "success")
    return redirect(url_for("citizen.complaint_detail", complaint_id=complaint.id))


@citizen_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    citizen_required()
    if request.method == "POST":
        current_user.name = request.form.get("name", "").strip() or current_user.name
        current_user.phone = request.form.get("phone", "").strip()
        current_user.language = request.form.get("language", "en")
        db.session.commit()
        flash("Profile updated.", "success")
    return render_template("citizen/profile.html")


@citizen_bp.route("/tracking", methods=["GET", "POST"])
@login_required
def tracking():
    citizen_required()
    complaint = None
    if request.method == "POST":
        reference = request.form.get("reference", "").strip()
        complaint = Complaint.query.filter_by(reference=reference,
                                               citizen_id=current_user.id).first()
        if not complaint:
            flash("No complaint with that reference is accessible to your account.", "warning")
    return render_template("citizen/tracking.html", complaint=complaint)


@citizen_bp.route("/complaints/<int:complaint_id>/acknowledgement")
@login_required
def acknowledgement(complaint_id):
    citizen_required()
    complaint = Complaint.query.get_or_404(complaint_id)
    if complaint.citizen_id != current_user.id:
        abort(403)
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas
        from io import BytesIO
        stream = BytesIO()
        pdf = canvas.Canvas(stream, pagesize=A4)
        pdf.setTitle(f"CIVICSHIELD Acknowledgement {complaint.reference}")
        pdf.setFillColorRGB(16 / 255, 29 / 255, 53 / 255)
        pdf.rect(0, 750, 595, 92, fill=1, stroke=0)
        pdf.setFillColorRGB(1, 1, 1)
        pdf.setFont("Helvetica-Bold", 20)
        pdf.drawString(50, 805, "CIVICSHIELD")
        pdf.setFont("Helvetica", 10)
        pdf.drawString(50, 785, "Secure Records. Transparent Justice.")
        pdf.setFillColorRGB(32 / 255, 43 / 255, 60 / 255)
        pdf.setFont("Helvetica-Bold", 16)
        pdf.drawString(50, 700, "Complaint Acknowledgement")
        pdf.setFont("Helvetica", 11)
        lines = [
            f"Reference: {complaint.reference}",
            f"Submission date: {complaint.created_at.strftime('%d %b %Y')}",
            f"Category: {complaint.category.name}",
            f"Current status: {complaint.status}",
            f"Blockchain reference: {complaint.canonical_hash or 'Not registered'}",
            "",
            "This is an academic prototype acknowledgement, not an official police FIR.",
        ]
        y = 660
        for line in lines:
            pdf.drawString(50, y, line)
            y -= 25
        pdf.save()
        stream.seek(0)
        return send_file(stream, mimetype="application/pdf", as_attachment=True,
                         download_name=f"{complaint.reference}-acknowledgement.pdf")
    except ImportError:
        flash("PDF support is not installed. Install reportlab from requirements.txt.", "warning")
        return redirect(url_for("citizen.complaint_detail", complaint_id=complaint.id)), 503


@citizen_bp.route("/complaints/<int:complaint_id>/qr")
@login_required
def qr_code(complaint_id):
    citizen_required()
    complaint = Complaint.query.get_or_404(complaint_id)
    if complaint.citizen_id != current_user.id:
        abort(403)
    try:
        import qrcode
        from io import BytesIO
        public_url = url_for("blockchain.public_verify", reference=complaint.reference,
                             _external=True)
        image = qrcode.make(public_url)
        stream = BytesIO()
        image.save(stream, format="PNG")
        stream.seek(0)
        return send_file(stream, mimetype="image/png",
                         download_name=f"{complaint.reference}-verification.png")
    except ImportError:
        flash("QR support is not installed. Install qrcode[pil] from requirements.txt.", "warning")
        return redirect(url_for("citizen.complaint_detail", complaint_id=complaint.id)), 503
