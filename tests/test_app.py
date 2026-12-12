import pytest
from app import create_app
from config import Config
from extensions import db
from models import User, ComplaintCategory, Complaint, OfficerAssignment, Evidence, Notification
from services.ai_service import classify_complaint, summarize_complaint
from services.complaint_service import generate_reference


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = False
    SECRET_KEY = "test-secret"


@pytest.fixture
def app():
    application = create_app(TestConfig)
    with application.app_context():
        yield application
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def test_landing_page(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"CIVICSHIELD" in response.data
    assert b'href="/police/dashboard"' in response.data
    assert b'href="/admin/dashboard"' in response.data


def test_staff_workspaces_require_login(client):
    for path in ("/police/dashboard", "/admin/dashboard"):
        response = client.get(path)
        assert response.status_code == 302
        assert "/login?next=" in response.headers["Location"]


def test_each_role_gets_its_own_dashboard_and_statistics(app, client):
    with app.app_context():
        citizens = User(name="Citizen", email="citizen-role@example.com", role="citizen")
        officer = User(name="Officer", email="police-role@example.com", role="police")
        admin = User(name="Administrator", email="admin-role@example.com", role="admin")
        for user in (citizens, officer, admin):
            user.set_password("test-password-123")
        db.session.add_all((citizens, officer, admin))
        db.session.flush()
        category = ComplaintCategory.query.first()
        complaint = Complaint(
            reference="CMP-2026-1001",
            citizen_id=citizens.id,
            category_id=category.id,
            title="Role-specific dashboard test",
            description="A sufficiently detailed complaint for dashboard role testing.",
            incident_date=__import__("datetime").date.today(),
            incident_location="Test location",
            status="Investigation in Progress",
        )
        db.session.add(complaint)
        db.session.flush()
        db.session.add(OfficerAssignment(
            complaint_id=complaint.id, officer_id=officer.id, assigned_by=admin.id
        ))
        db.session.commit()

    role_cases = (
        ("citizen", "/citizen/dashboard", b"Total Complaints",
         b"AI Assistant", ("/police/dashboard", "/admin/dashboard")),
        ("police", "/police/dashboard", b"Total Assigned Cases",
         b"Investigation Workspace", ("/citizen/dashboard", "/admin/dashboard")),
        ("admin", "/admin/dashboard", b"Total Citizens",
         b"Blockchain Monitoring", ("/citizen/dashboard", "/police/dashboard")),
    )
    for role, dashboard, statistic, navigation, forbidden_paths in role_cases:
        login = client.post("/login", data={
            "email": f"{role}-role@example.com", "password": "test-password-123"
        })
        assert login.status_code == 302
        assert login.headers["Location"].endswith(dashboard)
        response = client.get(dashboard)
        assert response.status_code == 200
        assert statistic in response.data
        assert navigation in response.data
        if role == "police":
            registration = client.post("/register", data={
                "name": "Unexpected Citizen",
                "email": "should-not-register@example.com",
                "password": "test-password-123",
            })
            assert registration.status_code == 302
            assert registration.headers["Location"].endswith("/police/dashboard")
        if role == "citizen":
            assert b"Under Investigation</span><strong>1" in response.data
            assert b"Resolved Complaints</span><strong>0" in response.data
        elif role == "police":
            assert b"Active Investigations</span><strong>1" in response.data
            assert b"Overdue Cases</span><strong>0" in response.data
        else:
            assert b"Total Police Officers</span><strong>1" in response.data
            assert b"Total Complaints</span><strong>1" in response.data
        for path in forbidden_paths:
            assert client.get(path).status_code == 403
        client.get("/logout")


def test_login_post_switches_an_authenticated_session_to_the_submitted_role(app, client):
    with app.app_context():
        citizen = User(name="Citizen", email="switch-citizen@example.com", role="citizen")
        admin = User(name="Administrator", email="switch-admin@example.com", role="admin")
        citizen.set_password("test-password-123")
        admin.set_password("test-password-123")
        db.session.add_all((citizen, admin))
        db.session.commit()

    client.post("/login", data={
        "email": "switch-citizen@example.com", "password": "test-password-123"
    })
    assert client.get("/login").headers["Location"].endswith("/citizen/dashboard")
    switch_page = client.get("/login?switch=1")
    assert switch_page.status_code == 200
    assert b"switch to a different account" in switch_page.data
    response = client.post("/login", data={
        "email": "switch-admin@example.com", "password": "test-password-123"
    })
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/admin/dashboard")
    assert client.get("/admin/dashboard").status_code == 200
    assert client.get("/citizen/dashboard").status_code == 403


def test_role_specific_sidebar_destinations_are_available(app, client):
    with app.app_context():
        officer = User(name="Officer", email="nav-police@example.com", role="police")
        officer.set_password("test-password-123")
        admin = User(name="Administrator", email="nav-admin@example.com", role="admin")
        admin.set_password("test-password-123")
        db.session.add_all((officer, admin))
        db.session.commit()

    client.post("/login", data={"email": "nav-police@example.com",
                                "password": "test-password-123"})
    police_paths = ("/police/new-complaints", "/police/investigation-workspace",
                    "/police/evidence", "/police/status-updates", "/police/reports",
                    "/police/overdue", "/police/notifications", "/police/profile")
    for path in police_paths:
        assert client.get(path).status_code == 200
    client.get("/logout")

    client.post("/login", data={"email": "nav-admin@example.com",
                                "password": "test-password-123"})
    admin_paths = ("/admin/citizens", "/admin/officers", "/admin/stations",
                   "/admin/complaints", "/admin/assignments", "/admin/monitoring",
                   "/admin/analytics", "/admin/reports", "/admin/blockchain",
                   "/admin/audit", "/admin/settings", "/admin/categories")
    for path in admin_paths:
        assert client.get(path).status_code == 200
    assert client.get("/admin/reports?format=csv").mimetype == "text/csv"
    response = client.post("/admin/officers", data={
        "name": "Managed Police",
        "email": "managed-police@example.com",
        "password": "test-password-123",
    })
    assert response.status_code == 200
    with app.app_context():
        managed_police = User.query.filter_by(email="managed-police@example.com").first()
        assert managed_police.role == "police"
    client.get("/logout")
    response = client.post("/login", data={
        "email": "managed-police@example.com",
        "password": "test-password-123",
    })
    assert response.headers["Location"].endswith("/police/dashboard")


def test_officer_case_actions_and_hash_verification_pages(app, client):
    with app.app_context():
        citizen = User(name="Citizen", email="case-citizen@example.com", role="citizen")
        officer = User(name="Officer", email="case-police@example.com", role="police")
        admin = User(name="Administrator", email="case-admin@example.com", role="admin")
        for user in (citizen, officer, admin):
            user.set_password("test-password-123")
        db.session.add_all((citizen, officer, admin))
        db.session.flush()
        complaint = Complaint(
            reference="CMP-2026-1002",
            citizen_id=citizen.id,
            category_id=ComplaintCategory.query.first().id,
            title="Investigation action test",
            description="A sufficiently detailed complaint for police action tests.",
            incident_date=__import__("datetime").date.today(),
            incident_location="Test location",
            canonical_hash="a" * 64,
        )
        db.session.add(complaint)
        db.session.flush()
        db.session.add(OfficerAssignment(
            complaint_id=complaint.id, officer_id=officer.id, assigned_by=admin.id
        ))
        evidence = Evidence(
            complaint_id=complaint.id, original_name="test.txt", stored_name="missing-test.txt",
            mime_type="text/plain", size_bytes=4, sha256="b" * 64, uploaded_by=citizen.id
        )
        db.session.add(evidence)
        db.session.commit()
        complaint_id = complaint.id
        evidence_id = evidence.id

    client.post("/login", data={"email": "case-police@example.com",
                                "password": "test-password-123"})
    assert client.get(f"/police/complaints/{complaint_id}").status_code == 200
    response = client.post(f"/police/complaints/{complaint_id}/acknowledge")
    assert response.status_code == 302
    with app.app_context():
        assert db.session.get(Complaint, complaint_id).status == "Under Review"

    response = client.post(f"/police/complaints/{complaint_id}/request-information",
                           data={"message": "Please provide the missing date."})
    assert response.status_code == 302
    response = client.post(f"/police/complaints/{complaint_id}", data={
        "status": "Investigation in Progress",
        "note": "The investigation has started.",
        "actions_taken": "Contacted the reporting party.",
    })
    assert response.status_code == 302
    response = client.post(f"/police/complaints/{complaint_id}", data={
        "status": "Resolved",
        "note": "The case review is complete.",
        "actions_taken": "Completed the investigation.",
    })
    assert response.status_code == 302
    assert client.get("/police/reports").status_code == 200
    assert b"Completed the investigation." in client.get("/police/reports").data
    assert b"Not configured" in client.get(
        f"/blockchain/complaints/{complaint_id}"
    ).data
    evidence_page = client.get(f"/blockchain/evidence/{evidence_id}/verify")
    assert evidence_page.status_code == 200
    assert b"Not configured" in evidence_page.data
    client.get("/logout")

    client.post("/login", data={"email": "case-citizen@example.com",
                                "password": "test-password-123"})
    assert b"Please provide the missing date." in client.get("/citizen/notifications").data


def test_role_registration_and_login(app, client):
    response = client.post("/register", data={
        "name": "Test Citizen",
        "email": "citizen@example.com",
        "password": "test-password-123",
        "phone": "123",
    })
    assert response.status_code == 302
    assert b"" in client.get("/citizen/dashboard").data
    with app.app_context():
        registered_user = User.query.filter_by(email="citizen@example.com").first()
        assert registered_user.role == "citizen"


def test_ai_classification_and_summary(app):
    assert classify_complaint("My mobile phone was stolen at the bus station") == "Theft"
    summary = summarize_complaint("A detailed incident occurred. The witness reported further facts.")
    assert "detailed incident" in summary


def test_citizen_cannot_access_other_complaint(app, client):
    with app.app_context():
        citizen = User(name="Citizen", email="one@example.com", role="citizen")
        citizen.set_password("test-password")
        other = User(name="Other", email="two@example.com", role="citizen")
        other.set_password("test-password")
        db.session.add_all([citizen, other])
        db.session.flush()
        category = ComplaintCategory.query.first()
        complaint = Complaint(reference="CMP-2026-9999", citizen_id=other.id,
                              category_id=category.id, title="Private complaint",
                              description="Private complaint description", incident_date=__import__("datetime").date.today(),
                              incident_location="Demo")
        db.session.add(complaint)
        db.session.commit()
        citizen_id = citizen.id
        complaint_id = complaint.id
    client.post("/login", data={"email": "one@example.com", "password": "test-password"})
    response = client.get(f"/citizen/complaints/{complaint_id}")
    assert response.status_code == 403


def test_complete_complaint_assignment_and_status_workflow(app, client):
    with app.app_context():
        citizen = User(name="Workflow Citizen", email="workflow-citizen@example.com", role="citizen")
        officer = User(name="Workflow Officer", email="workflow-police@example.com", role="police")
        admin = User(name="Workflow Admin", email="workflow-admin@example.com", role="admin")
        for user in (citizen, officer, admin):
            user.set_password("test-password-123")
        db.session.add_all((citizen, officer, admin))
        db.session.commit()
        category_id = ComplaintCategory.query.first().id

    client.post("/login", data={
        "email": "workflow-citizen@example.com",
        "password": "test-password-123",
    })
    response = client.post("/citizen/complaints/new", data={
        "title": "Workflow complaint",
        "category_id": str(category_id),
        "description": "A detailed complaint description for the complete workflow test.",
        "incident_location": "Workflow test location",
        "incident_date": "2026-12-12",
        "incident_time": "13:46",
        "additional_info": "Submitted through the test client.",
    })
    assert response.status_code == 302

    with app.app_context():
        complaint = Complaint.query.filter_by(title="Workflow complaint").one()
        complaint_id = complaint.id
        officer = User.query.filter_by(email="workflow-police@example.com").one()
        officer_id = officer.id

    client.get("/logout")
    client.post("/login", data={
        "email": "workflow-admin@example.com",
        "password": "test-password-123",
    })
    response = client.post(f"/admin/complaints/{complaint_id}/assign", data={
        "officer_id": str(officer_id),
        "return_to": "assignments",
    })
    assert response.status_code == 302

    with app.app_context():
        assert Complaint.query.get(complaint_id).status == "Assigned"

    client.get("/logout")
    client.post("/login", data={
        "email": "workflow-police@example.com",
        "password": "test-password-123",
    })
    assert client.get(f"/police/complaints/{complaint_id}").status_code == 200
    response = client.post(f"/police/complaints/{complaint_id}", data={
        "status": "Investigation in Progress",
        "note": "The officer started the approved investigation.",
        "actions_taken": "Reviewed records and contacted witnesses.",
    })
    assert response.status_code == 302

    with app.app_context():
        assert Complaint.query.get(complaint_id).status == "Investigation in Progress"

    client.get("/logout")
    client.post("/login", data={
        "email": "workflow-citizen@example.com",
        "password": "test-password-123",
    })
    notification_page = client.get("/citizen/notifications")
    assert notification_page.status_code == 200
    assert b"Investigation in Progress" in notification_page.data
