from .notes import notes_bp
from .search import search_bp
from .chat import chat_bp
from .voice import voice_bp
from .duplicates import duplicates_bp
from .collections import collections_bp
from .learning import learning_bp

def register_routes(app):
    """Register all route blueprints."""
    app.register_blueprint(notes_bp, url_prefix='/api/notes')
    app.register_blueprint(search_bp, url_prefix='/api/search')
    app.register_blueprint(chat_bp, url_prefix='/api/chat')
    app.register_blueprint(voice_bp, url_prefix='/api/voice')
    app.register_blueprint(duplicates_bp, url_prefix='/api/duplicates')
    app.register_blueprint(collections_bp, url_prefix='/api/collections')
    app.register_blueprint(learning_bp, url_prefix='/api/learning')
