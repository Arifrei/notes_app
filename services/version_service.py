"""
Version Service
Manages note version history (max 3 versions per note).
"""
import json
from typing import Dict, Any, List, Optional
from models.database import get_db
from models.note import Note
from flask import current_app


class VersionService:
    """Service for managing note versions."""

    MAX_VERSIONS = 3

    @staticmethod
    def save_version(
        note_id: int,
        change_type: str,
        description: Optional[str] = None
    ) -> int:
        """
        Save a version snapshot before making changes.

        Args:
            note_id: Note ID
            change_type: Type of change ('user_edit', 'ai_cleanup', 'summary_regen')
            description: Optional description of the change

        Returns:
            Version ID
        """
        db = get_db()
        note = Note.get_by_id(note_id)
        if not note:
            raise ValueError(f"Note {note_id} not found")

        # Get sections snapshot if applicable
        sections = Note.get_sections(note_id)
        sections_snapshot = json.dumps(sections) if sections else None

        # Get current versions
        versions = VersionService.get_versions(note_id)

        # If at max, delete oldest
        if len(versions) >= VersionService.MAX_VERSIONS:
            oldest = versions[-1]
            db.execute('DELETE FROM note_versions WHERE id = ?', (oldest['id'],))

        # Shift version numbers up
        for v in versions:
            db.execute(
                'UPDATE note_versions SET version_number = version_number + 1 WHERE id = ?',
                (v['id'],)
            )

        # Create new version as version 1
        cursor = db.execute('''
            INSERT INTO note_versions
            (note_id, version_number, display_text, sections_snapshot, change_type, change_description)
            VALUES (?, 1, ?, ?, ?, ?)
        ''', (note_id, note.get('display_text'), sections_snapshot, change_type, description))

        db.commit()
        return cursor.lastrowid

    @staticmethod
    def get_versions(note_id: int) -> List[Dict[str, Any]]:
        """
        Get all versions for a note, ordered by version number.

        Returns:
            List of version dicts
        """
        db = get_db()
        rows = db.execute('''
            SELECT * FROM note_versions
            WHERE note_id = ?
            ORDER BY version_number ASC
        ''', (note_id,)).fetchall()

        return [dict(row) for row in rows]

    @staticmethod
    def get_version(note_id: int, version_number: int) -> Optional[Dict[str, Any]]:
        """Get a specific version."""
        db = get_db()
        row = db.execute('''
            SELECT * FROM note_versions
            WHERE note_id = ? AND version_number = ?
        ''', (note_id, version_number)).fetchone()

        if row:
            version = dict(row)
            if version.get('sections_snapshot'):
                version['sections'] = json.loads(version['sections_snapshot'])
            return version
        return None

    @staticmethod
    def restore_version(note_id: int, version_number: int) -> Dict[str, Any]:
        """
        Restore a note to a previous version.
        This creates a new version of the current state before restoring.

        Args:
            note_id: Note ID
            version_number: Version to restore

        Returns:
            Restored note
        """
        version = VersionService.get_version(note_id, version_number)
        if not version:
            raise ValueError(f"Version {version_number} not found for note {note_id}")

        # Save current state as a version first
        VersionService.save_version(
            note_id,
            'restore',
            f'Before restoring to version {version_number}'
        )

        # Restore display_text
        Note.update(note_id, display_text=version.get('display_text'))

        # Restore sections if applicable
        if version.get('sections'):
            Note.set_sections(note_id, version['sections'])

        return Note.get_by_id(note_id)

    @staticmethod
    def get_diff(note_id: int, version_number: int) -> Dict[str, Any]:
        """
        Get diff between current state and a version.

        Returns:
            {
                'current': str,
                'version': str,
                'diff_html': str
            }
        """
        import difflib

        note = Note.get_by_id(note_id)
        version = VersionService.get_version(note_id, version_number)

        if not note or not version:
            return {}

        current_text = note.get('display_text', '')
        version_text = version.get('display_text', '')

        # Generate diff
        differ = difflib.HtmlDiff()
        diff_html = differ.make_table(
            version_text.splitlines(),
            current_text.splitlines(),
            fromdesc=f'Version {version_number}',
            todesc='Current',
            context=True
        )

        return {
            'current': current_text,
            'version': version_text,
            'diff_html': diff_html
        }
