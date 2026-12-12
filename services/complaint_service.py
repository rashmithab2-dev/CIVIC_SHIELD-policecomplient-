import hashlib
import json
from datetime import date
from extensions import db
from models import Complaint


def generate_reference():
    year = date.today().year
    count = Complaint.query.count() + 1
    while Complaint.query.filter_by(reference=f"CMP-{year}-{count:04d}").first():
        count += 1
    return f"CMP-{year}-{count:04d}"


def canonical_complaint_hash(complaint):
    payload = {
        "reference": complaint.reference,
        "title": complaint.title,
        "description": complaint.description,
        "category_id": complaint.category_id,
        "incident_date": complaint.incident_date.isoformat(),
        "incident_location": complaint.incident_location,
        "citizen_id": complaint.citizen_id,
        "created_at": complaint.created_at.isoformat(),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def audit_hash(action, record_type, record_id, details):
    import json
    payload = json.dumps({
        "action": action,
        "record_type": record_type,
        "record_id": str(record_id),
        "details": details or "",
    }, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
