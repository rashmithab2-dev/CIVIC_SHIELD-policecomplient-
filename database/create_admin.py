import os
import getpass
from app import create_app
from extensions import db
from models import User


app = create_app()
with app.app_context():
    email = input("Administrator email: ").strip().lower()
    name = input("Administrator name: ").strip() or "CIVICSHIELD Administrator"
    password = getpass.getpass("Administrator password (10+ characters): ")
    if len(password) < 10:
        raise SystemExit("Password must contain at least 10 characters.")
    existing = User.query.filter_by(email=email).first()
    if existing:
        raise SystemExit("An account with this email already exists.")
    admin = User(name=name, email=email, role="admin")
    admin.set_password(password)
    db.session.add(admin)
    db.session.commit()
    print("Secure administrator account created.")
