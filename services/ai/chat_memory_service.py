"""
Chat Memory Service
Persists lightweight conversation state and recent messages.
"""
from __future__ import annotations

import json
import uuid
from typing import Any, Dict, List, Optional, Tuple

from models.database import get_db


class ChatMemoryService:
    """Persistence layer for chat conversation history and state."""

    @staticmethod
    def get_or_create_session(session_id: Optional[str] = None) -> Tuple[str, Dict[str, Any]]:
        """Return an existing session state or create a new session."""
        if session_id:
            existing = ChatMemoryService._load_session(session_id)
            if existing is not None:
                return session_id, existing

        new_id = str(uuid.uuid4())
        ChatMemoryService._upsert_session(new_id, {})
        return new_id, {}

    @staticmethod
    def get_recent_messages(session_id: str, limit: int = 8) -> List[Dict[str, str]]:
        """Get recent conversation messages (oldest to newest)."""
        db = ChatMemoryService._safe_db()
        if not db:
            return []

        rows = db.execute(
            """
            SELECT role, content
            FROM chat_messages
            WHERE session_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (session_id, max(1, int(limit))),
        ).fetchall()

        messages = [dict(row) for row in rows]
        messages.reverse()
        return messages

    @staticmethod
    def save_state(session_id: str, state: Dict[str, Any]) -> None:
        """Persist conversation state for a session."""
        ChatMemoryService._upsert_session(session_id, state or {})

    @staticmethod
    def append_message(session_id: str, role: str, content: str) -> None:
        """Persist a single chat turn message."""
        db = ChatMemoryService._safe_db()
        if not db:
            return

        role = (role or "").strip().lower()
        if role not in {"user", "assistant", "system"}:
            role = "assistant"

        text = (content or "").strip()
        if not text:
            return

        db.execute(
            """
            INSERT INTO chat_messages (session_id, role, content)
            VALUES (?, ?, ?)
            """,
            (session_id, role, text),
        )
        db.execute(
            "UPDATE chat_sessions SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (session_id,),
        )
        db.commit()

    @staticmethod
    def record_turn(session_id: str, user_message: str, assistant_message: str) -> None:
        """Persist both user and assistant messages for one turn."""
        ChatMemoryService.append_message(session_id, "user", user_message)
        ChatMemoryService.append_message(session_id, "assistant", assistant_message)

    @staticmethod
    def _load_session(session_id: str) -> Optional[Dict[str, Any]]:
        db = ChatMemoryService._safe_db()
        if not db:
            return None

        row = db.execute(
            "SELECT state FROM chat_sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        if not row:
            return None

        state_text = row["state"] if isinstance(row, dict) else row[0]
        try:
            parsed = json.loads(state_text) if state_text else {}
            return parsed if isinstance(parsed, dict) else {}
        except (TypeError, json.JSONDecodeError):
            return {}

    @staticmethod
    def _upsert_session(session_id: str, state: Dict[str, Any]) -> None:
        db = ChatMemoryService._safe_db()
        if not db:
            return

        state_json = json.dumps(state or {})
        db.execute(
            """
            INSERT INTO chat_sessions (id, state)
            VALUES (?, ?)
            ON CONFLICT(id) DO UPDATE SET
                state = excluded.state,
                updated_at = CURRENT_TIMESTAMP
            """,
            (session_id, state_json),
        )
        db.commit()

    @staticmethod
    def _safe_db():
        try:
            return get_db()
        except Exception:
            # Allows ChatService unit tests to run without Flask app context.
            return None
