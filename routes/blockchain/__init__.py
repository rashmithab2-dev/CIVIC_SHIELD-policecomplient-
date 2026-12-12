import hashlib
import os
from flask import Blueprint, render_template, abort, request, current_app
from flask_login import login_required, current_user
from extensions import db
from models import Complaint, Evidence, BlockchainTransaction, AuditLog
from services.blockchain_service import (load_contract, send_contract_transaction,
                                         BlockchainUnavailableError, safe_timestamp)
from services.evidence_service import sha256_file

blockchain_bp = Blueprint("blockchain", __name__, url_prefix="/blockchain")


def _can_access_complaint(complaint):
    if current_user.role == "admin":
        return True
    if current_user.role == "citizen":
        return complaint.citizen_id == current_user.id
    if current_user.role in ("police", "officer"):
        return any(a.officer_id == current_user.id and a.active
                   for a in complaint.assignments)
    return False


def _complaint_chain_state(complaint):
    if not current_app.config.get("BLOCKCHAIN_CONTRACT_ADDRESS"):
        return {"chain_hash": None, "chain_registered": False,
                "chain_status": "Not configured", "chain_error": "Blockchain contract is not configured."}
    try:
        _, contract = load_contract(current_app)
        chain_hash, registered_at, exists = contract.functions.getComplaint(
            complaint.reference
        ).call()
    except (BlockchainUnavailableError, RuntimeError, ValueError) as exc:
        return {"chain_hash": None, "chain_registered": False,
                "chain_status": "Unavailable", "chain_error": str(exc)}
    stored_hash = chain_hash.hex().removeprefix("0x")
    matches = bool(exists and complaint.canonical_hash
                   and stored_hash.lower() == complaint.canonical_hash.lower())
    return {
        "chain_hash": stored_hash if exists else None,
        "chain_registered": bool(exists),
        "chain_status": "Verified" if matches else ("Hash mismatch" if exists else "Not registered"),
        "chain_error": None,
        "chain_registered_at": registered_at if exists else None,
    }


def _render_complaint_verification(complaint, **context):
    transactions = BlockchainTransaction.query.filter_by(
        complaint_id=complaint.id
    ).order_by(BlockchainTransaction.timestamp.desc()).all()
    return render_template("shared/blockchain_verification.html",
                           complaint=complaint, transactions=transactions,
                           **_complaint_chain_state(complaint), **context)


def _evidence_chain_state(evidence):
    if not current_app.config.get("BLOCKCHAIN_CONTRACT_ADDRESS"):
        return {"blockchain_verified": None, "blockchain_status": "Not configured",
                "blockchain_error": "Blockchain contract is not configured."}
    try:
        _, contract = load_contract(current_app)
        verified = contract.functions.verifyEvidence(
            evidence.id, bytes.fromhex(evidence.sha256)
        ).call()
    except (BlockchainUnavailableError, RuntimeError, ValueError) as exc:
        return {"blockchain_verified": None, "blockchain_status": "Unavailable",
                "blockchain_error": str(exc)}
    return {"blockchain_verified": bool(verified),
            "blockchain_status": "Verified" if verified else "Not registered or hash mismatch",
            "blockchain_error": None}


def _render_evidence_verification(evidence, current_hash, **context):
    file_verified = bool(current_hash and current_hash == evidence.sha256)
    return render_template(
        "shared/evidence_verification.html",
        evidence=evidence,
        current_hash=current_hash,
        verified=file_verified,
        **_evidence_chain_state(evidence),
        **context,
    )


@blockchain_bp.route("/verify/<reference>")
def public_verify(reference):
    complaint = Complaint.query.filter_by(reference=reference).first()
    if not complaint:
        return render_template("shared/public_verify.html", found=False, reference=reference)
    success = BlockchainTransaction.query.filter_by(
        complaint_id=complaint.id, transaction_type="Complaint Registration", success=True
    ).first()
    evidence_ok = bool(complaint.evidence)
    return render_template("shared/public_verify.html", found=True, complaint=complaint,
                           registered=bool(success), evidence_ok=evidence_ok)


@blockchain_bp.route("/complaints/<int:complaint_id>")
@login_required
def complaint_verification(complaint_id):
    complaint = Complaint.query.get_or_404(complaint_id)
    if not _can_access_complaint(complaint):
        abort(403)
    return _render_complaint_verification(complaint)


@blockchain_bp.route("/complaints/<int:complaint_id>/register", methods=["POST"])
@login_required
def register_complaint(complaint_id):
    if current_user.role not in ("citizen", "admin"):
        abort(403)
    complaint = Complaint.query.get_or_404(complaint_id)
    if not _can_access_complaint(complaint):
        abort(403)
    try:
        web3, contract = load_contract(current_app)
        tx_hash, receipt = send_contract_transaction(
            current_app,
            lambda: contract.functions.registerComplaint(
                complaint.reference,
                bytes.fromhex(complaint.canonical_hash or hashlib.sha256(
                    complaint.description.encode("utf-8")).hexdigest()),
            ),
        )
        block_time = safe_timestamp(receipt, web3)
        tx = BlockchainTransaction(
            complaint_id=complaint.id,
            transaction_type="Complaint Registration",
            tx_hash=tx_hash,
            event_hash=complaint.canonical_hash,
            block_number=receipt.blockNumber,
            timestamp=block_time,
            success=True,
        )
        db.session.add(tx)
        db.session.commit()
        return _render_complaint_verification(
            complaint, success_message="Complaint hash registered on blockchain."
        )
    except (BlockchainUnavailableError, RuntimeError, ValueError) as exc:
        tx = BlockchainTransaction(
            complaint_id=complaint.id,
            transaction_type="Complaint Registration",
            event_hash=complaint.canonical_hash or "",
            success=False,
            error=str(exc),
        )
        db.session.add(tx)
        db.session.commit()
        return _render_complaint_verification(
            complaint, error_message=str(exc)
        ), 503


@blockchain_bp.route("/evidence/<int:evidence_id>/register", methods=["POST"])
@login_required
def register_evidence(evidence_id):
    evidence = Evidence.query.get_or_404(evidence_id)
    complaint = evidence.complaint
    if not _can_access_complaint(complaint):
        abort(403)
    try:
        web3, contract = load_contract(current_app)
        tx_hash, receipt = send_contract_transaction(
            current_app,
            lambda: contract.functions.registerEvidence(
                evidence.id,
                bytes.fromhex(evidence.sha256),
            ),
        )
        block_time = safe_timestamp(receipt, web3)
        tx = BlockchainTransaction(
            complaint_id=complaint.id,
            evidence_id=evidence.id,
            transaction_type="Evidence Registration",
            tx_hash=tx_hash,
            event_hash=evidence.sha256,
            block_number=receipt.blockNumber,
            timestamp=block_time,
            success=True,
        )
        db.session.add(tx)
        db.session.commit()
        return _render_evidence_verification(
            evidence, evidence.sha256,
            success_message="Evidence hash registration transaction confirmed."
        )
    except (BlockchainUnavailableError, RuntimeError, ValueError) as exc:
        tx = BlockchainTransaction(
            complaint_id=complaint.id,
            evidence_id=evidence.id,
            transaction_type="Evidence Registration",
            event_hash=evidence.sha256,
            success=False,
            error=str(exc),
        )
        db.session.add(tx)
        db.session.commit()
        current_hash = ""
        try:
            current_hash = sha256_file(os.path.join(
                current_app.config["UPLOAD_FOLDER"], evidence.stored_name
            ))
        except FileNotFoundError:
            pass
        return _render_evidence_verification(
            evidence, current_hash, error_message=str(exc)
        ), 503
@blockchain_bp.route("/evidence/<int:evidence_id>/verify")
@login_required
def verify_evidence(evidence_id):
    evidence = Evidence.query.get_or_404(evidence_id)
    complaint = evidence.complaint
    if not _can_access_complaint(complaint):
        abort(403)
    path = os.path.join(current_app.config["UPLOAD_FOLDER"], evidence.stored_name)
    try:
        current_hash = sha256_file(path)
        verified = current_hash == evidence.sha256
    except FileNotFoundError:
        current_hash = ""
        verified = False
    db.session.add(AuditLog(actor_id=current_user.id, action="EVIDENCE_VERIFIED",
                            record_type="Evidence", record_id=str(evidence.id),
                            details=f"Verified={verified}",
                            ip_address=request.remote_addr,
                            event_hash=hashlib.sha256(
                                f"{evidence.id}:{current_hash}".encode("utf-8")).hexdigest()))
    db.session.commit()
    return _render_evidence_verification(evidence, current_hash)
