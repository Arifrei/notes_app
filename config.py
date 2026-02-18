import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(dotenv_path=BASE_DIR / '.env')


def _env(name, default=None):
    """Read env var with uppercase/lowercase fallback."""
    return os.getenv(name, os.getenv(name.lower(), default))

class Config:
    # Flask
    SECRET_KEY = _env('SECRET_KEY', 'dev-secret-key-change-in-production')
    DEBUG = _env('FLASK_DEBUG', '1') == '1'
    APP_ENV = _env('APP_ENV', _env('FLASK_ENV', 'development')).strip().lower()
    IS_PRODUCTION = APP_ENV in ('production', 'prod')
    PIN_LOCK_IN_DEV = _env('PIN_LOCK_IN_DEV', '0') == '1'
    APP_PIN = _env('APP_PIN', '')
    PIN_LOCK_ENABLED = bool(APP_PIN) and (IS_PRODUCTION or PIN_LOCK_IN_DEV)

    # Database
    # Development defaults to local SQLite.
    # Production/staging should provide DATABASE_URL for remote Postgres.
    DATABASE_PATH = _env('DATABASE_PATH', 'data/notes.db')
    DATABASE_URL = _env('DATABASE_URL')
    DB_BACKEND = (
        'postgres'
        if APP_ENV in ('production', 'prod', 'staging')
        else _env('DB_BACKEND', 'sqlite').strip().lower()
    )

    # OpenAI
    OPENAI_API_KEY = _env('OPENAI_API_KEY')

    # AI Models
    EMBEDDING_MODEL = 'text-embedding-3-small'
    CHAT_MODEL = _env('CHAT_MODEL', 'gpt-4.1')
    WHISPER_MODEL = 'whisper-1'
    SOFTWARE_STRUCTURE_MODEL = CHAT_MODEL
    SOFTWARE_METADATA_MODEL = CHAT_MODEL
    SOFTWARE_LINE_CLASSIFIER_MODEL = CHAT_MODEL
    SOFTWARE_LINE_VERIFIER_MODEL = CHAT_MODEL

    # Software processing behavior
    SOFTWARE_SHORT_NOTE_MAX_LINES = int(_env('SOFTWARE_SHORT_NOTE_MAX_LINES', '8'))
    SOFTWARE_SHORT_NOTE_MAX_CHARS = int(_env('SOFTWARE_SHORT_NOTE_MAX_CHARS', '600'))
    SOFTWARE_LINE_CONFIDENCE_THRESHOLD = float(_env('SOFTWARE_LINE_CONFIDENCE_THRESHOLD', '0.85'))
    SOFTWARE_ENABLE_AI_SEGMENTATION = _env('SOFTWARE_ENABLE_AI_SEGMENTATION', '1') == '1'

    # Chat behavior
    CHAT_CREATE_CLARIFY_THRESHOLD = float(_env('CHAT_CREATE_CLARIFY_THRESHOLD', '0.85'))

    # Duplicate Detection Thresholds
    DUPLICATE_HIGH_THRESHOLD = 0.85
    DUPLICATE_MEDIUM_THRESHOLD = 0.75

    # Version History
    MAX_VERSIONS_PER_NOTE = 3

    # Learning
    AUTO_REBUILD_PREFERENCES_AFTER = 20  # corrections
