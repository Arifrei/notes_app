from flask import Flask, render_template
from config import Config
from models.database import init_db, close_db
from routes import register_routes
import os

def create_app():
    """Create and configure the Flask application."""
    app = Flask(__name__)
    app.config.from_object(Config)

    # Ensure data directory exists
    os.makedirs('data', exist_ok=True)

    # Register database teardown
    app.teardown_appcontext(close_db)

    # Initialize database once at startup
    with app.app_context():
        init_db()

    # Register API routes
    register_routes(app)

    # Serve the single-page app
    @app.route('/')
    def index():
        return render_template('index.html')

    return app

if __name__ == '__main__':
    app = create_app()
    app.run(debug=True, port=5002)
