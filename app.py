from flask import Flask, jsonify, redirect, render_template, request, session, url_for
from config import Config
from models.database import init_db, close_db
from routes import register_routes
import os
import re


def create_app():
    """Create and configure the Flask application."""
    app = Flask(__name__)
    app.config.from_object(Config)

    if app.config.get('PIN_LOCK_ENABLED'):
        app_pin = app.config.get('APP_PIN', '')
        if not re.fullmatch(r'\d{6,}', app_pin):
            raise ValueError('APP_PIN must contain only digits and be at least 6 characters long.')

    # Ensure data directory exists
    os.makedirs('data', exist_ok=True)

    # Register database teardown
    app.teardown_appcontext(close_db)

    # Initialize database once at startup
    with app.app_context():
        init_db()

    # Register API routes
    register_routes(app)

    @app.before_request
    def enforce_pin_lock():
        if not app.config.get('PIN_LOCK_ENABLED'):
            return None

        if request.path.startswith('/static/'):
            return None

        if request.endpoint in ('unlock', 'lock_session'):
            return None

        if session.get('pin_unlocked'):
            return None

        if request.path.startswith('/api/'):
            return jsonify({'error': 'PIN unlock required'}), 401

        return redirect(url_for('unlock', next=request.path))

    @app.route('/lock', methods=['GET'])
    def lock_session():
        session.pop('pin_unlocked', None)

        if not app.config.get('PIN_LOCK_ENABLED'):
            return redirect(url_for('index'))

        return redirect(url_for('unlock'))

    @app.route('/unlock', methods=['GET', 'POST'])
    def unlock():
        if not app.config.get('PIN_LOCK_ENABLED'):
            return redirect(url_for('index'))

        error = None
        if request.method == 'POST':
            provided_pin = (request.form.get('pin') or '').strip()
            if not re.fullmatch(r'\d{6,}', provided_pin):
                error = 'PIN must be at least 6 digits'
            elif provided_pin == app.config.get('APP_PIN'):
                session['pin_unlocked'] = True
                next_path = request.args.get('next') or url_for('index')
                if not next_path.startswith('/'):
                    next_path = url_for('index')
                return redirect(next_path)
            else:
                error = 'Invalid PIN'

        return render_template('unlock.html', error=error)

    # Serve the single-page app
    @app.route('/')
    def index():
        return render_template('index.html')

    return app

if __name__ == '__main__':
    app = create_app()
    app.run(debug=True, port=5002)
