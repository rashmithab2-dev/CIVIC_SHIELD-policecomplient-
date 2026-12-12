from extensions import db
from models import Notification


def notify(user_id, title, message, complaint_id=None):
    db.session.add(Notification(
        user_id=user_id,
        complaint_id=complaint_id,
        title=title,
        message=message,
    ))
