import os
from app import create_app
from extensions import db
from models import PoliceStation, User


DEMO_ACCOUNTS = (
    ("citizen.demo@civicshield.test", "CIVICSHIELD Demo Citizen", "citizen", "Citizen@12345"),
    ("police.demo@civicshield.test", "CIVICSHIELD Demo Police", "police", "Police@12345"),
    ("admin.demo@civicshield.test", "CIVICSHIELD Demo Administrator", "admin", "Admin@12345"),
)


if os.getenv("CIVICSHIELD_ENABLE_DEMO_SEEDING", "").lower() != "true":
    raise SystemExit(
        "Set CIVICSHIELD_ENABLE_DEMO_SEEDING=true to create local demo accounts."
    )

app = create_app()
with app.app_context():
    existing_accounts = {
        email: User.query.filter_by(email=email).first()
        for email, _, _, _ in DEMO_ACCOUNTS
    }
    collisions = [
        email for email, name, _, _ in DEMO_ACCOUNTS
        if existing_accounts[email] and existing_accounts[email].name != name
    ]
    if collisions:
        raise SystemExit(
            "Refusing to modify accounts that are not named demo accounts: "
            + ", ".join(collisions)
        )

    station = PoliceStation.query.first()
    credentials = []
    for email, name, role, password in DEMO_ACCOUNTS:
        user = existing_accounts[email]
        if not user:
            user = User(name=name, email=email, role=role)
            db.session.add(user)
        user.role = role
        user.is_active = True
        user.failed_attempts = 0
        user.locked_until = None
        if role == "police" and station:
            user.station_id = station.id
        user.set_password(password)
        credentials.append((email, role, password))
    db.session.commit()

for email, role, password in credentials:
    print(f"Role: {role}\nEmail: {email}\nPassword: {password}\n")
print("Demo credentials are fixed only for local demonstration mode.")
