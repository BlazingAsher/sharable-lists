from flask import Flask, jsonify
from flask_cors import CORS
from werkzeug.exceptions import HTTPException
from app.config import get_config
from app.flask_deps import close_db
from app.api import auth, users, groups, lists, entries

def create_app():
    """Create and configure Flask application."""
    app = Flask(__name__)
    
    # Load configuration
    config = get_config()
    app.config.from_object(config)
    
    # Enable CORS
    CORS(app, origins=config.CORS_ORIGINS)
    
    # Register teardown handlers
    app.teardown_appcontext(close_db)
    
    # Register blueprints
    app.register_blueprint(auth.bp, url_prefix='/api/auth')
    app.register_blueprint(users.bp, url_prefix='/api/users')
    app.register_blueprint(groups.bp, url_prefix='/api/groups')
    app.register_blueprint(lists.bp, url_prefix='/api/lists')
    app.register_blueprint(entries.bp, url_prefix='/api/entries')
    
    # Error handlers
    @app.errorhandler(HTTPException)
    def handle_exception(e):
        """Return JSON instead of HTML for HTTP errors."""
        return jsonify({
            "code": e.code,
            "name": e.name,
            "description": e.description,
        }), e.code
    
    @app.errorhandler(Exception)
    def handle_unexpected_error(e):
        """Handle unexpected errors."""
        app.logger.error(f"Unexpected error: {str(e)}")
        return jsonify({
            "code": 500,
            "name": "Internal Server Error",
            "description": "An unexpected error occurred"
        }), 500
    
    # Health check endpoint
    @app.route('/health')
    def health_check():
        return jsonify({"status": "healthy"})
    
    return app