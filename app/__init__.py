
from flask import Flask, jsonify, render_template
from sqlalchemy import text

from config import Config
from app.extensions import db, migrate, login_manager, csrf


def create_app():

    app = Flask(__name__)

    # 1. Load configuration
    app.config.from_object(Config)

    # 2. Initialize extensions
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)
    csrf.init_app(app)

    # 3. Flask-Login configuration
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please login to access this page."

    # 4. Register database models
    from app import models
    from app.models import User

    # 5. Load logged-in user from database
    @login_manager.user_loader
    def load_user(user_id):
        try:
            return db.session.get(User, int(user_id))
        except (ValueError, TypeError):
            return None

    # 6. Import blueprints
    from app.main.routes import main_bp
    from app.auth.routes import auth_bp
    from app.inventory import inventory_bp
    from app.billing import billing_bp

    # 7. Register blueprints
    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp, url_prefix="/auth")
    app.register_blueprint(inventory_bp)
    app.register_blueprint(billing_bp)

    # 8. Application health check
    @app.route("/health")
    def health():
        return jsonify({
            "status": "success",
            "application": "Vighnesh StoreHub",
            "message": "Application is running"
        })

    # 9. Database health check
    @app.route("/health/db")
    def database_health():
        try:
            db.session.execute(text("SELECT 1"))

            return jsonify({
                "status": "success",
                "database": "connected"
            })

        except Exception:
            app.logger.exception("Database health check failed")

            return jsonify({
                "status": "error",
                "database": "disconnected"
            }), 503

    # 10. Handle 404 errors
    @app.errorhandler(404)
    def page_not_found(error):
        return render_template("errors/404.html"), 404

    return app
