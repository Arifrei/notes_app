import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    # Flask
    SECRET_KEY = os.getenv('SECRET_KEY', 'dev-secret-key-change-in-production')
    DEBUG = os.getenv('FLASK_DEBUG', '1') == '1'
    APP_ENV = os.getenv('APP_ENV', os.getenv('FLASK_ENV', 'development')).lower()

    # Database
    # Development defaults to local SQLite.
    # Production/staging should provide DATABASE_URL for remote Postgres.
    DATABASE_PATH = os.getenv('DATABASE_PATH', 'data/notes.db')
    DATABASE_URL = os.getenv('DATABASE_URL')
    DB_BACKEND = (
        'postgres'
        if APP_ENV in ('production', 'staging')
        else os.getenv('DB_BACKEND', 'sqlite').lower()
    )

    # OpenAI
    OPENAI_API_KEY = os.getenv('OPENAI_API_KEY')

    # AI Models
    EMBEDDING_MODEL = 'text-embedding-3-small'
    CHAT_MODEL = 'gpt-4o-mini'  # Use gpt-4.1 for higher quality
    WHISPER_MODEL = 'whisper-1'
    SOFTWARE_STRUCTURE_MODEL = os.getenv('SOFTWARE_STRUCTURE_MODEL', CHAT_MODEL)
    SOFTWARE_METADATA_MODEL = os.getenv('SOFTWARE_METADATA_MODEL', CHAT_MODEL)
    SOFTWARE_LINE_CLASSIFIER_MODEL = os.getenv('SOFTWARE_LINE_CLASSIFIER_MODEL', 'gpt-4.1')
    SOFTWARE_LINE_VERIFIER_MODEL = os.getenv('SOFTWARE_LINE_VERIFIER_MODEL', 'gpt-4.1')

    # Software processing behavior
    SOFTWARE_SHORT_NOTE_MAX_LINES = int(os.getenv('SOFTWARE_SHORT_NOTE_MAX_LINES', '8'))
    SOFTWARE_SHORT_NOTE_MAX_CHARS = int(os.getenv('SOFTWARE_SHORT_NOTE_MAX_CHARS', '600'))
    SOFTWARE_LINE_CONFIDENCE_THRESHOLD = float(os.getenv('SOFTWARE_LINE_CONFIDENCE_THRESHOLD', '0.85'))

    # Duplicate Detection Thresholds
    DUPLICATE_HIGH_THRESHOLD = 0.85
    DUPLICATE_MEDIUM_THRESHOLD = 0.75

    # Version History
    MAX_VERSIONS_PER_NOTE = 3

    # Learning
    AUTO_REBUILD_PREFERENCES_AFTER = 20  # corrections
