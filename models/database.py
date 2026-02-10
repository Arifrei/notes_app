import os
import re
import sqlite3
from typing import Any, Iterable, Optional, Sequence
from flask import g, current_app

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:  # pragma: no cover - optional in local sqlite-only dev
    psycopg2 = None
    RealDictCursor = None


class CursorAdapter:
    """Normalize cursor behavior across sqlite3 and psycopg2."""

    def __init__(self, cursor: Any, lastrowid: Optional[int] = None):
        self._cursor = cursor
        self._lastrowid = lastrowid

    @property
    def lastrowid(self) -> Optional[int]:
        if self._lastrowid is not None:
            return self._lastrowid
        return getattr(self._cursor, "lastrowid", None)

    def fetchone(self):
        return self._cursor.fetchone()

    def fetchall(self):
        return self._cursor.fetchall()

    def close(self):
        return self._cursor.close()

    def __iter__(self):
        return iter(self._cursor)


class DBAdapter:
    """Connection wrapper with unified execute/commit API."""

    def __init__(self, backend: str, conn: Any):
        self.backend = backend
        self._conn = conn

    def execute(self, query: str, params: Optional[Sequence[Any]] = None) -> CursorAdapter:
        params = params or []
        if self.backend == "sqlite":
            cur = self._conn.execute(query, params)
            return CursorAdapter(cur, getattr(cur, "lastrowid", None))

        converted = _convert_qmark_to_pyformat(query)
        cur = self._conn.cursor(cursor_factory=RealDictCursor)
        cur.execute(converted, params)

        lastrowid = None
        if _is_insert_without_returning(query):
            try:
                seq_cur = self._conn.cursor()
                seq_cur.execute("SELECT LASTVAL()")
                row = seq_cur.fetchone()
                if row:
                    lastrowid = row[0]
                seq_cur.close()
            except Exception:
                lastrowid = None

        return CursorAdapter(cur, lastrowid)

    def executemany(self, query: str, seq_of_params: Iterable[Sequence[Any]]):
        if self.backend == "sqlite":
            return self._conn.executemany(query, seq_of_params)
        converted = _convert_qmark_to_pyformat(query)
        cur = self._conn.cursor()
        cur.executemany(converted, seq_of_params)
        return cur

    def executescript(self, script: str):
        if self.backend == "sqlite":
            return self._conn.executescript(script)

        cur = self._conn.cursor()
        for stmt in _split_sql_script(script):
            cur.execute(stmt)
        cur.close()

    def commit(self):
        return self._conn.commit()

    def rollback(self):
        return self._conn.rollback()

    def close(self):
        return self._conn.close()


def _is_insert_without_returning(query: str) -> bool:
    lower = query.strip().lower()
    return lower.startswith("insert into") and " returning " not in lower


def _convert_qmark_to_pyformat(query: str) -> str:
    """
    Convert sqlite-style '?' placeholders to psycopg2 '%s'.
    Ignores question marks inside quoted strings.
    """
    out = []
    in_single = False
    in_double = False
    i = 0
    while i < len(query):
        ch = query[i]

        if ch == "'" and not in_double:
            in_single = not in_single
            out.append(ch)
            i += 1
            continue

        if ch == '"' and not in_single:
            in_double = not in_double
            out.append(ch)
            i += 1
            continue

        if ch == "?" and not in_single and not in_double:
            out.append("%s")
        else:
            out.append(ch)
        i += 1

    return "".join(out)


def _split_sql_script(script: str) -> list[str]:
    """Split SQL script into statements by ';' while respecting quoted strings."""
    statements = []
    current = []
    in_single = False
    in_double = False

    for ch in script:
        if ch == "'" and not in_double:
            in_single = not in_single
            current.append(ch)
            continue
        if ch == '"' and not in_single:
            in_double = not in_double
            current.append(ch)
            continue
        if ch == ";" and not in_single and not in_double:
            stmt = "".join(current).strip()
            if stmt:
                statements.append(stmt)
            current = []
            continue
        current.append(ch)

    tail = "".join(current).strip()
    if tail:
        statements.append(tail)
    return statements


def _get_db_backend() -> str:
    backend = (current_app.config.get("DB_BACKEND") or "sqlite").lower()
    if backend not in ("sqlite", "postgres"):
        raise ValueError(f"Unsupported DB_BACKEND: {backend}")
    return backend


def _build_sqlite_conn():
    db_path = current_app.config["DATABASE_PATH"]
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _build_postgres_conn():
    if psycopg2 is None:
        raise RuntimeError("psycopg2 is required for Postgres backend")

    database_url = current_app.config.get("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL must be set when DB_BACKEND=postgres")

    conn = psycopg2.connect(database_url)
    conn.autocommit = False
    return conn


def get_db():
    """Get database adapter for current request."""
    if "db" not in g:
        backend = _get_db_backend()
        if backend == "postgres":
            conn = _build_postgres_conn()
        else:
            conn = _build_sqlite_conn()
        g.db = DBAdapter(backend, conn)
    return g.db


def close_db(e=None):
    """Close database connection."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _sqlite_schema_to_postgres(sql: str) -> str:
    converted = sql
    converted = re.sub(
        r"\bINTEGER\s+PRIMARY\s+KEY\s+AUTOINCREMENT\b",
        "BIGSERIAL PRIMARY KEY",
        converted,
        flags=re.IGNORECASE,
    )
    converted = re.sub(r"\bBLOB\b", "BYTEA", converted, flags=re.IGNORECASE)
    return converted


def init_db():
    """Initialize database with schema for active backend."""
    db = get_db()
    schema = POSTGRES_SCHEMA if db.backend == "postgres" else SQLITE_SCHEMA
    db.executescript(schema)
    db.commit()


SQLITE_SCHEMA = '''
-- Notes table - the central entity
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type TEXT NOT NULL DEFAULT 'general' CHECK(type IN ('software_eval', 'meeting', 'general')),
    user_title TEXT,
    raw_text TEXT NOT NULL,
    display_text TEXT,
    is_deleted INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- AI Metadata (suggestions stored separately)
CREATE TABLE IF NOT EXISTS note_ai_metadata (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id INTEGER UNIQUE NOT NULL,
    suggested_title TEXT,
    suggested_type TEXT,
    type_confidence REAL DEFAULT 0.0,
    categories TEXT,
    summary TEXT,
    processed_at TIMESTAMP,
    model_version TEXT,
    FOREIGN KEY (note_id) REFERENCES notes(id) ON DELETE CASCADE
);

-- Structured sections for software evaluation notes
CREATE TABLE IF NOT EXISTS note_sections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id INTEGER NOT NULL,
    section_type TEXT NOT NULL,
    section_title TEXT NOT NULL,
    content TEXT NOT NULL,
    order_index INTEGER DEFAULT 0,
    is_ai_generated INTEGER DEFAULT 1,
    is_user_modified INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (note_id) REFERENCES notes(id) ON DELETE CASCADE
);

-- Per-line software note classification for accuracy/audit
CREATE TABLE IF NOT EXISTS software_line_classification (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id INTEGER NOT NULL,
    line_number INTEGER NOT NULL,
    line_text TEXT NOT NULL,
    label TEXT NOT NULL CHECK(label IN ('feature', 'pro', 'con', 'observation', 'other')),
    confidence REAL DEFAULT 0.0,
    reason TEXT,
    source TEXT,
    needs_review INTEGER DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (note_id) REFERENCES notes(id) ON DELETE CASCADE,
    UNIQUE(note_id, line_number)
);

-- Software verdict (explicit status field)
CREATE TABLE IF NOT EXISTS software_verdict (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id INTEGER UNIQUE NOT NULL,
    verdict TEXT CHECK(verdict IN ('usable', 'promising', 'rejected', 'needs_retest')),
    verdict_notes TEXT,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (note_id) REFERENCES notes(id) ON DELETE CASCADE
);

-- Meeting-specific metadata
CREATE TABLE IF NOT EXISTS meeting_metadata (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id INTEGER UNIQUE NOT NULL,
    meeting_date DATE,
    attendees TEXT,
    duration_minutes INTEGER,
    decisions TEXT,
    action_items TEXT,
    follow_ups TEXT,
    original_transcript TEXT,
    summary TEXT,
    FOREIGN KEY (note_id) REFERENCES notes(id) ON DELETE CASCADE
);

-- Version history (max 3 per note)
CREATE TABLE IF NOT EXISTS note_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id INTEGER NOT NULL,
    version_number INTEGER NOT NULL,
    display_text TEXT,
    sections_snapshot TEXT,
    change_type TEXT,
    change_description TEXT,
    changed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (note_id) REFERENCES notes(id) ON DELETE CASCADE,
    UNIQUE(note_id, version_number)
);

-- Tags
CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Note-Tags junction
CREATE TABLE IF NOT EXISTS note_tags (
    note_id INTEGER NOT NULL,
    tag_id INTEGER NOT NULL,
    is_suggested INTEGER DEFAULT 1,
    is_accepted INTEGER DEFAULT 0,
    suggested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    accepted_at TIMESTAMP,
    PRIMARY KEY (note_id, tag_id),
    FOREIGN KEY (note_id) REFERENCES notes(id) ON DELETE CASCADE,
    FOREIGN KEY (tag_id) REFERENCES tags(id) ON DELETE CASCADE
);

-- Aliases (alternative names for search)
CREATE TABLE IF NOT EXISTS note_aliases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id INTEGER NOT NULL,
    alias TEXT NOT NULL,
    is_user_created INTEGER DEFAULT 0,
    FOREIGN KEY (note_id) REFERENCES notes(id) ON DELETE CASCADE
);

-- Embeddings (stored as BLOBs)
CREATE TABLE IF NOT EXISTS embeddings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id INTEGER NOT NULL,
    embedding_type TEXT NOT NULL,
    vector BLOB NOT NULL,
    text_hash TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (note_id) REFERENCES notes(id) ON DELETE CASCADE,
    UNIQUE(note_id, embedding_type)
);

-- Collections (read-only saved views in v1)
CREATE TABLE IF NOT EXISTS collections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT,
    is_system_suggested INTEGER DEFAULT 0,
    is_accepted INTEGER DEFAULT 0,
    filter_type TEXT,
    filter_tags TEXT,
    sort_by TEXT DEFAULT 'updated_at',
    sort_order TEXT DEFAULT 'desc',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Note-Collections junction
CREATE TABLE IF NOT EXISTS note_collections (
    note_id INTEGER NOT NULL,
    collection_id INTEGER NOT NULL,
    added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (note_id, collection_id),
    FOREIGN KEY (note_id) REFERENCES notes(id) ON DELETE CASCADE,
    FOREIGN KEY (collection_id) REFERENCES collections(id) ON DELETE CASCADE
);

-- Related notes (similarity links)
CREATE TABLE IF NOT EXISTS related_notes (
    note_id INTEGER NOT NULL,
    related_note_id INTEGER NOT NULL,
    similarity_score REAL NOT NULL,
    relationship_type TEXT DEFAULT 'semantic',
    PRIMARY KEY (note_id, related_note_id),
    FOREIGN KEY (note_id) REFERENCES notes(id) ON DELETE CASCADE,
    FOREIGN KEY (related_note_id) REFERENCES notes(id) ON DELETE CASCADE
);

-- Duplicate candidates
CREATE TABLE IF NOT EXISTS duplicate_candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id INTEGER NOT NULL,
    duplicate_note_id INTEGER NOT NULL,
    similarity_score REAL NOT NULL,
    status TEXT DEFAULT 'pending',
    detected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    resolved_at TIMESTAMP,
    FOREIGN KEY (note_id) REFERENCES notes(id) ON DELETE CASCADE,
    FOREIGN KEY (duplicate_note_id) REFERENCES notes(id) ON DELETE CASCADE
);

-- Correction logs (for learning loop)
CREATE TABLE IF NOT EXISTS correction_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id INTEGER,
    correction_type TEXT NOT NULL,
    ai_suggestion TEXT,
    user_correction TEXT,
    context TEXT,
    logged_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (note_id) REFERENCES notes(id) ON DELETE SET NULL
);

-- User preferences (rebuilt from corrections)
CREATE TABLE IF NOT EXISTS user_preferences (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    preference_type TEXT NOT NULL,
    rule TEXT NOT NULL,
    examples TEXT,
    confidence REAL DEFAULT 0.0,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Chat sessions (persistent conversation memory)
CREATE TABLE IF NOT EXISTS chat_sessions (
    id TEXT PRIMARY KEY,
    state TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Chat message history per session
CREATE TABLE IF NOT EXISTS chat_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('user', 'assistant', 'system')),
    content TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (session_id) REFERENCES chat_sessions(id) ON DELETE CASCADE
);

-- Indexes for performance
CREATE INDEX IF NOT EXISTS idx_notes_type ON notes(type);
CREATE INDEX IF NOT EXISTS idx_notes_created ON notes(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_notes_updated ON notes(updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_notes_deleted ON notes(is_deleted);
CREATE INDEX IF NOT EXISTS idx_note_sections_note ON note_sections(note_id);
CREATE INDEX IF NOT EXISTS idx_line_classification_note ON software_line_classification(note_id);
CREATE INDEX IF NOT EXISTS idx_embeddings_note ON embeddings(note_id);
CREATE INDEX IF NOT EXISTS idx_note_tags_note ON note_tags(note_id);
CREATE INDEX IF NOT EXISTS idx_related_notes_note ON related_notes(note_id);
CREATE INDEX IF NOT EXISTS idx_note_collections_collection ON note_collections(collection_id);
CREATE INDEX IF NOT EXISTS idx_chat_messages_session ON chat_messages(session_id);
CREATE INDEX IF NOT EXISTS idx_chat_messages_created ON chat_messages(created_at DESC);
'''

# Backward compatibility for modules that imported SCHEMA directly.
SCHEMA = SQLITE_SCHEMA
POSTGRES_SCHEMA = _sqlite_schema_to_postgres(SQLITE_SCHEMA)
