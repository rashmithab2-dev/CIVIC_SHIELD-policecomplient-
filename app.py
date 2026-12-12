import os
from flask import Flask, render_template
from config import Config
from extensions import db, login_manager, csrf
from database import init_db
import models


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        return models.User.query.get(int(user_id))

    from routes.auth import auth_bp
    from routes.citizen import citizen_bp
    from routes.police import police_bp
    from routes.admin import admin_bp
    from routes.blockchain import blockchain_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(citizen_bp)
    app.register_blueprint(police_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(blockchain_bp)

    @app.route("/")
    def index():
        return render_template("shared/landing.html")

    @app.route("/about")
    def about():
        return render_template("shared/about.html")

    @app.context_processor
    def inject_globals():
        return {"app_name": "CIVICSHIELD", "tagline": "Secure Records. Transparent Justice."}

    @app.errorhandler(403)
    def forbidden(error):
        return render_template("shared/error.html", code=403, message="You do not have access to this resource."), 403

    @app.errorhandler(404)
    def not_found(error):
        return render_template("shared/error.html", code=404, message="The requested page was not found."), 404

    init_db(app)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    seed_data(app)
    return app


def seed_data(app):
    with app.app_context():
        for name in ("Theft", "Cybercrime", "Missing Person", "Lost Documents",
                     "Harassment", "Fraud", "Property Disputes", "Other"):
            if not models.ComplaintCategory.query.filter_by(name=name).first():
                db.session.add(models.ComplaintCategory(name=name))
        if not models.PoliceStation.query.first():
            db.session.add(models.PoliceStation(
                name="Central Demo Police Station",
                address="Demonstration Address, Not an operational police station",
                contact_number="Not for emergencies",
                latitude=17.3850,
                longitude=78.4867,
                is_demo=True,
            ))
        db.session.commit()


if __name__ == "__main__":
    application = create_app()
    application.run(debug=os.getenv("FLASK_DEBUG", "false").lower() == "true")
