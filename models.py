from datetime import datetime, timezone
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class User(UserMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(180), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, index=True)
    phone = db.Column(db.String(20))
    language = db.Column(db.String(5), default="en")
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    station_id = db.Column(db.Integer, db.ForeignKey("police_stations.id"))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    failed_attempts = db.Column(db.Integer, default=0, nullable=False)
    locked_until = db.Column(db.DateTime(timezone=True))

    station = db.relationship("PoliceStation", back_populates="officers")
    complaints = db.relationship("Complaint", back_populates="citizen", foreign_keys="Complaint.citizen_id")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def is_locked(self):
        return bool(self.locked_until and self.locked_until > utcnow())

    @property
    def normalized_role(self):
        role = (self.role or "").strip().lower().replace("-", "_").replace(" ", "_")
        if role in ("officer", "police_officer"):
            return "police"
        if role in ("government", "administrator", "super_admin"):
            return "admin"
        return role


class PoliceStation(db.Model):
    __tablename__ = "police_stations"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(180), nullable=False)
    address = db.Column(db.String(255), nullable=False)
    contact_number = db.Column(db.String(30))
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    is_demo = db.Column(db.Boolean, default=True)
    officers = db.relationship("User", back_populates="station")


class ComplaintCategory(db.Model):
    __tablename__ = "complaint_categories"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    description = db.Column(db.String(255))
    active = db.Column(db.Boolean, default=True)


class Complaint(db.Model):
    __tablename__ = "complaints"
    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(db.String(30), unique=True, nullable=False, index=True)
    citizen_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    category_id = db.Column(db.Integer, db.ForeignKey("complaint_categories.id"), nullable=False)
    station_id = db.Column(db.Integer, db.ForeignKey("police_stations.id"))
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    incident_date = db.Column(db.Date, nullable=False)
    incident_time = db.Column(db.String(10))
    incident_location = db.Column(db.String(255), nullable=False)
    additional_info = db.Column(db.Text)
    status = db.Column(db.String(40), default="Submitted", nullable=False, index=True)
    rejection_reason = db.Column(db.Text)
    priority = db.Column(db.String(20), default="Normal")
    ai_category = db.Column(db.String(80))
    ai_summary = db.Column(db.Text)
    canonical_hash = db.Column(db.String(64))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    resolved_at = db.Column(db.DateTime(timezone=True))

    citizen = db.relationship("User", back_populates="complaints", foreign_keys=[citizen_id])
    category = db.relationship("ComplaintCategory")
    station = db.relationship("PoliceStation")
    evidence = db.relationship("Evidence", back_populates="complaint", cascade="all, delete-orphan")
    assignments = db.relationship("OfficerAssignment", back_populates="complaint", cascade="all, delete-orphan")
    updates = db.relationship("InvestigationUpdate", back_populates="complaint", cascade="all, delete-orphan")
    blockchain_transactions = db.relationship("BlockchainTransaction", back_populates="complaint")
    notifications = db.relationship("Notification", back_populates="complaint")
    feedback = db.relationship("Feedback", back_populates="complaint", uselist=False)


class Evidence(db.Model):
    __tablename__ = "evidence"
    id = db.Column(db.Integer, primary_key=True)
    complaint_id = db.Column(db.Integer, db.ForeignKey("complaints.id"), nullable=False, index=True)
    original_name = db.Column(db.String(255), nullable=False)
    stored_name = db.Column(db.String(255), nullable=False)
    mime_type = db.Column(db.String(100), nullable=False)
    size_bytes = db.Column(db.Integer, nullable=False)
    sha256 = db.Column(db.String(64), nullable=False)
    uploaded_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    uploaded_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    complaint = db.relationship("Complaint", back_populates="evidence")


class OfficerAssignment(db.Model):
    __tablename__ = "officer_assignments"
    id = db.Column(db.Integer, primary_key=True)
    complaint_id = db.Column(db.Integer, db.ForeignKey("complaints.id"), nullable=False, index=True)
    officer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    assigned_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    assigned_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    active = db.Column(db.Boolean, default=True)
    complaint = db.relationship("Complaint", back_populates="assignments")
    officer = db.relationship("User", foreign_keys=[officer_id])


class InvestigationUpdate(db.Model):
    __tablename__ = "investigation_updates"
    id = db.Column(db.Integer, primary_key=True)
    complaint_id = db.Column(db.Integer, db.ForeignKey("complaints.id"), nullable=False, index=True)
    officer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    status = db.Column(db.String(40), nullable=False)
    note = db.Column(db.Text, nullable=False)
    actions_taken = db.Column(db.Text)
    report_path = db.Column(db.String(255))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    complaint = db.relationship("Complaint", back_populates="updates")
    officer = db.relationship("User")


class BlockchainTransaction(db.Model):
    __tablename__ = "blockchain_transactions"
    id = db.Column(db.Integer, primary_key=True)
    complaint_id = db.Column(db.Integer, db.ForeignKey("complaints.id"), nullable=False, index=True)
    evidence_id = db.Column(db.Integer, db.ForeignKey("evidence.id"))
    transaction_type = db.Column(db.String(40), nullable=False)
    tx_hash = db.Column(db.String(66))
    event_hash = db.Column(db.String(64), nullable=False)
    block_number = db.Column(db.Integer)
    timestamp = db.Column(db.DateTime(timezone=True), default=utcnow)
    success = db.Column(db.Boolean, default=False)
    error = db.Column(db.Text)
    complaint = db.relationship("Complaint", back_populates="blockchain_transactions")


class Notification(db.Model):
    __tablename__ = "notifications"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    complaint_id = db.Column(db.Integer, db.ForeignKey("complaints.id"))
    title = db.Column(db.String(180), nullable=False)
    message = db.Column(db.Text, nullable=False)
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    complaint = db.relationship("Complaint", back_populates="notifications")


class Feedback(db.Model):
    __tablename__ = "feedback"
    id = db.Column(db.Integer, primary_key=True)
    complaint_id = db.Column(db.Integer, db.ForeignKey("complaints.id"), unique=True, nullable=False)
    citizen_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    rating = db.Column(db.Integer, nullable=False)
    comments = db.Column(db.Text)
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    complaint = db.relationship("Complaint", back_populates="feedback")


class AuditLog(db.Model):
    __tablename__ = "audit_logs"
    id = db.Column(db.Integer, primary_key=True)
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    action = db.Column(db.String(100), nullable=False, index=True)
    record_type = db.Column(db.String(50))
    record_id = db.Column(db.String(50))
    details = db.Column(db.Text)
    ip_address = db.Column(db.String(45))
    event_hash = db.Column(db.String(64))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)


class EscalationRecord(db.Model):
    __tablename__ = "escalation_records"
    id = db.Column(db.Integer, primary_key=True)
    complaint_id = db.Column(db.Integer, db.ForeignKey("complaints.id"), nullable=False)
    reason = db.Column(db.String(255), nullable=False)
    supervisor_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    resolved = db.Column(db.Boolean, default=False)
