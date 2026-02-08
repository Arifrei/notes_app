"""
Duplicate Detection Service
Handles duplicate detection and merge operations.
"""
import json
from typing import Dict, Any, List, Optional
from models.database import get_db
from models.note import Note
from services.embedding_service import EmbeddingService
from services.version_service import VersionService
from services.ai.openai_client import embed
from flask import current_app


class DuplicateService:
    """Service for duplicate detection and merging."""

    @staticmethod
    def check_duplicates(
        content: str,
        exclude_note_id: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Check for potential duplicates of content.

        Args:
            content: Note content to check
            exclude_note_id: Note ID to exclude (for updates)

        Returns:
            {
                'has_duplicates': bool,
                'high_confidence': [{'note': dict, 'score': float}, ...],
                'medium_confidence': [{'note': dict, 'score': float}, ...],
                'highest_score': float
            }
        """
        if not content or not content.strip():
            return {
                'has_duplicates': False,
                'high_confidence': [],
                'medium_confidence': [],
                'highest_score': 0.0
            }

        try:
            # Generate embedding
            embedding = embed(content)

            # Get thresholds from config
            high_threshold = current_app.config.get('DUPLICATE_HIGH_THRESHOLD', 0.85)
            medium_threshold = current_app.config.get('DUPLICATE_MEDIUM_THRESHOLD', 0.75)

            exclude_ids = [exclude_note_id] if exclude_note_id else None

            # Find duplicates
            result = EmbeddingService.find_duplicates(
                embedding,
                high_threshold=high_threshold,
                medium_threshold=medium_threshold,
                exclude_note_ids=exclude_ids
            )

            # Enrich with note data
            high = []
            for note_id, score in result['high']:
                note = Note.get_by_id(note_id)
                if note:
                    high.append({'note': note, 'score': score})

            medium = []
            for note_id, score in result['medium']:
                note = Note.get_by_id(note_id)
                if note:
                    medium.append({'note': note, 'score': score})

            return {
                'has_duplicates': len(high) > 0 or len(medium) > 0,
                'high_confidence': high,
                'medium_confidence': medium,
                'highest_score': result['highest_score']
            }

        except Exception as e:
            print(f"Duplicate check error: {e}")
            return {
                'has_duplicates': False,
                'high_confidence': [],
                'medium_confidence': [],
                'highest_score': 0.0,
                'error': str(e)
            }

    @staticmethod
    def record_duplicate_candidate(
        note_id: int,
        duplicate_note_id: int,
        similarity_score: float
    ) -> int:
        """Record a duplicate candidate for later resolution."""
        db = get_db()
        cursor = db.execute('''
            INSERT INTO duplicate_candidates
            (note_id, duplicate_note_id, similarity_score, status)
            VALUES (?, ?, ?, 'pending')
        ''', (note_id, duplicate_note_id, similarity_score))
        db.commit()
        return cursor.lastrowid

    @staticmethod
    def get_pending_duplicates() -> List[Dict[str, Any]]:
        """Get all pending duplicate candidates."""
        db = get_db()
        rows = db.execute('''
            SELECT dc.*, n1.user_title as note_title, n2.user_title as dup_title
            FROM duplicate_candidates dc
            JOIN notes n1 ON dc.note_id = n1.id
            JOIN notes n2 ON dc.duplicate_note_id = n2.id
            WHERE dc.status = 'pending'
            ORDER BY dc.similarity_score DESC
        ''').fetchall()

        results = []
        for row in rows:
            results.append({
                'id': row['id'],
                'note': Note.get_by_id(row['note_id']),
                'duplicate': Note.get_by_id(row['duplicate_note_id']),
                'similarity_score': row['similarity_score'],
                'detected_at': row['detected_at']
            })
        return results

    @staticmethod
    def dismiss_duplicate(candidate_id: int):
        """Mark a duplicate candidate as dismissed."""
        db = get_db()
        db.execute('''
            UPDATE duplicate_candidates
            SET status = 'dismissed', resolved_at = CURRENT_TIMESTAMP
            WHERE id = ?
        ''', (candidate_id,))
        db.commit()

    @staticmethod
    def merge_notes(
        target_note_id: int,
        source_note_id: int,
        merge_mode: str = 'append'
    ) -> Dict[str, Any]:
        """
        Merge source note into target note.

        Args:
            target_note_id: Note to merge into
            source_note_id: Note to merge from
            merge_mode: 'append' or 'replace'

        Returns:
            Merged note
        """
        target = Note.get_by_id(target_note_id)
        source = Note.get_by_id(source_note_id)

        if not target or not source:
            raise ValueError("One or both notes not found")

        # Save version before merge
        VersionService.save_version(
            target_note_id,
            'merge',
            f'Before merging with note {source_note_id}'
        )

        if merge_mode == 'append':
            # Append source content to target
            new_content = target.get('display_text', '')
            if new_content:
                new_content += '\n\n---\n\n'
            new_content += source.get('display_text') or source.get('raw_text', '')

            Note.update(target_note_id, display_text=new_content)

        elif merge_mode == 'replace':
            # Replace target content with source
            Note.update(
                target_note_id,
                display_text=source.get('display_text') or source.get('raw_text')
            )

        # Soft delete source note
        Note.delete(source_note_id)

        # Update any duplicate candidate records
        db = get_db()
        db.execute('''
            UPDATE duplicate_candidates
            SET status = 'merged', resolved_at = CURRENT_TIMESTAMP
            WHERE (note_id = ? AND duplicate_note_id = ?)
               OR (note_id = ? AND duplicate_note_id = ?)
        ''', (target_note_id, source_note_id, source_note_id, target_note_id))
        db.commit()

        return Note.get_by_id(target_note_id)

    @staticmethod
    def add_alias(note_id: int, alias: str, is_user_created: bool = True):
        """Add an alias to a note for better search matching."""
        db = get_db()
        db.execute('''
            INSERT INTO note_aliases (note_id, alias, is_user_created)
            VALUES (?, ?, ?)
        ''', (note_id, alias, 1 if is_user_created else 0))
        db.commit()

    @staticmethod
    def get_aliases(note_id: int) -> List[str]:
        """Get all aliases for a note."""
        db = get_db()
        rows = db.execute(
            'SELECT alias FROM note_aliases WHERE note_id = ?',
            (note_id,)
        ).fetchall()
        return [row['alias'] for row in rows]
