from datetime import datetime
from .database import get_db

class Note:
    """Note model with CRUD operations."""

    VALID_TYPES = ('software_eval', 'meeting', 'general')

    @staticmethod
    def create(raw_text, note_type='general', user_title=None, display_text=None):
        """
        Create a new note.
        raw_text is immutable after creation.
        """
        if note_type not in Note.VALID_TYPES:
            raise ValueError(f"Invalid note type: {note_type}")

        db = get_db()
        cursor = db.execute(
            '''INSERT INTO notes (type, user_title, raw_text, display_text)
               VALUES (?, ?, ?, ?)''',
            (note_type, user_title, raw_text, display_text or raw_text)
        )
        db.commit()
        return cursor.lastrowid

    @staticmethod
    def get_by_id(note_id, include_deleted=False):
        """Get a single note by ID with all metadata."""
        db = get_db()

        query = '''
            SELECT n.*,
                   m.suggested_title, m.suggested_type, m.type_confidence,
                   m.categories, m.summary as ai_summary,
                   v.verdict, v.verdict_notes
            FROM notes n
            LEFT JOIN note_ai_metadata m ON n.id = m.note_id
            LEFT JOIN software_verdict v ON n.id = v.note_id
            WHERE n.id = ?
        '''
        if not include_deleted:
            query += ' AND n.is_deleted = 0'

        row = db.execute(query, (note_id,)).fetchone()
        if row:
            note = dict(row)
            # Get sections for software_eval notes
            if note['type'] == 'software_eval':
                note['sections'] = Note.get_sections(note_id)
                note['line_classification'] = Note.get_line_classification(note_id)
            # Get meeting metadata
            elif note['type'] == 'meeting':
                note['meeting'] = Note.get_meeting_metadata(note_id)
            return note
        return None

    @staticmethod
    def get_all(note_type=None, include_deleted=False, limit=100, offset=0, sort_by='updated_at', sort_order='desc'):
        """Get all notes with optional filtering."""
        db = get_db()

        query = '''
            SELECT n.*,
                   m.suggested_title
            FROM notes n
            LEFT JOIN note_ai_metadata m ON n.id = m.note_id
            WHERE 1=1
        '''
        params = []

        if not include_deleted:
            query += ' AND n.is_deleted = 0'

        if note_type and note_type in Note.VALID_TYPES:
            query += ' AND n.type = ?'
            params.append(note_type)

        # Validate sort column
        valid_sorts = ('created_at', 'updated_at', 'user_title')
        if sort_by not in valid_sorts:
            sort_by = 'updated_at'
        sort_order = 'DESC' if sort_order.lower() == 'desc' else 'ASC'

        query += f' ORDER BY n.{sort_by} {sort_order} LIMIT ? OFFSET ?'
        params.extend([limit, offset])

        rows = db.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def update(note_id, **kwargs):
        """
        Update a note.
        CRITICAL: raw_text cannot be modified except by explicit user action.
        """
        allowed_fields = ['user_title', 'display_text', 'type']

        # Only allow raw_text update if explicitly flagged as user edit
        if 'raw_text' in kwargs:
            if not kwargs.pop('_user_edit_flag', False):
                raise ValueError("raw_text cannot be modified by AI operations")
            allowed_fields.append('raw_text')

        updates = {k: v for k, v in kwargs.items() if k in allowed_fields}
        if not updates:
            return False

        # Validate type if being updated
        if 'type' in updates and updates['type'] not in Note.VALID_TYPES:
            raise ValueError(f"Invalid note type: {updates['type']}")

        db = get_db()
        set_clause = ', '.join(f'{k} = ?' for k in updates.keys())
        values = list(updates.values())
        values.append(note_id)

        db.execute(
            f'UPDATE notes SET {set_clause}, updated_at = CURRENT_TIMESTAMP WHERE id = ?',
            values
        )
        db.commit()
        return True

    @staticmethod
    def delete(note_id, hard_delete=False):
        """Soft delete a note (or hard delete if specified)."""
        db = get_db()
        if hard_delete:
            db.execute('DELETE FROM notes WHERE id = ?', (note_id,))
        else:
            db.execute(
                'UPDATE notes SET is_deleted = 1, updated_at = CURRENT_TIMESTAMP WHERE id = ?',
                (note_id,)
            )
        db.commit()
        return True

    @staticmethod
    def restore(note_id):
        """Restore a soft-deleted note."""
        db = get_db()
        db.execute(
            'UPDATE notes SET is_deleted = 0, updated_at = CURRENT_TIMESTAMP WHERE id = ?',
            (note_id,)
        )
        db.commit()
        return True

    @staticmethod
    def search(query, note_type=None, limit=50):
        """Basic text search in titles and content."""
        db = get_db()

        sql = '''
            SELECT * FROM notes
            WHERE is_deleted = 0
            AND (user_title LIKE ? OR raw_text LIKE ? OR display_text LIKE ?)
        '''
        params = [f'%{query}%', f'%{query}%', f'%{query}%']

        if note_type and note_type in Note.VALID_TYPES:
            sql += ' AND type = ?'
            params.append(note_type)

        sql += ' ORDER BY updated_at DESC LIMIT ?'
        params.append(limit)

        rows = db.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    # Section methods for software_eval notes
    @staticmethod
    def get_sections(note_id):
        """Get all sections for a note."""
        db = get_db()
        rows = db.execute(
            '''SELECT * FROM note_sections WHERE note_id = ? ORDER BY order_index''',
            (note_id,)
        ).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def set_sections(note_id, sections):
        """Replace all sections for a note. Handles both flat and nested subsection formats."""
        db = get_db()
        # Delete existing sections
        db.execute('DELETE FROM note_sections WHERE note_id = ?', (note_id,))

        # Insert new sections
        for idx, section in enumerate(sections):
            # Handle nested subsection format (new structure)
            if 'subsections' in section:
                # Flatten subsections into content string
                content_parts = []
                for sub in section['subsections']:
                    content_parts.append(f"### {sub['title']}\n{sub['content']}")
                content = '\n\n'.join(content_parts)
            else:
                # Old flat format - use content directly
                content = section.get('content', '')

            db.execute(
                '''INSERT INTO note_sections
                   (note_id, section_type, section_title, content, order_index, is_ai_generated)
                   VALUES (?, ?, ?, ?, ?, ?)''',
                (note_id, section['type'], section['title'], content,
                 idx, section.get('is_ai_generated', 1))
            )
        db.commit()

    @staticmethod
    def update_section(note_id, section_type, content):
        """Update a specific section, marking it as user-modified."""
        db = get_db()
        db.execute(
            '''UPDATE note_sections
               SET content = ?, is_user_modified = 1
               WHERE note_id = ? AND section_type = ?''',
            (content, note_id, section_type)
        )
        db.commit()

    @staticmethod
    def get_line_classification(note_id):
        """Get per-line software classification for a note."""
        db = get_db()
        rows = db.execute(
            '''SELECT line_number, line_text, label, confidence, reason, source, needs_review
               FROM software_line_classification
               WHERE note_id = ?
               ORDER BY line_number''',
            (note_id,)
        ).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def set_line_classification(note_id, line_items):
        """Replace per-line software classification for a note."""
        db = get_db()
        db.execute('DELETE FROM software_line_classification WHERE note_id = ?', (note_id,))

        for item in line_items or []:
            line_number = item.get('line_number')
            line_text = item.get('text', '')
            label = item.get('label')

            if not isinstance(line_number, int):
                continue
            if label not in ('feature', 'pro', 'con', 'observation', 'other'):
                continue

            try:
                confidence = float(item.get('confidence', 0.0))
            except (TypeError, ValueError):
                confidence = 0.0

            db.execute(
                '''INSERT INTO software_line_classification
                   (note_id, line_number, line_text, label, confidence, reason, source, needs_review)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
                (
                    note_id,
                    line_number,
                    line_text,
                    label,
                    max(0.0, min(1.0, confidence)),
                    item.get('reason'),
                    item.get('source'),
                    1 if item.get('needs_review') else 0
                )
            )

        db.commit()

    @staticmethod
    def clear_sections(note_id):
        """Remove all structured sections for a note."""
        db = get_db()
        db.execute('DELETE FROM note_sections WHERE note_id = ?', (note_id,))
        db.commit()

    @staticmethod
    def clear_line_classification(note_id):
        """Remove all software line classification rows for a note."""
        db = get_db()
        db.execute('DELETE FROM software_line_classification WHERE note_id = ?', (note_id,))
        db.commit()

    # Meeting metadata methods
    @staticmethod
    def get_meeting_metadata(note_id):
        """Get meeting metadata for a note."""
        db = get_db()
        row = db.execute(
            'SELECT * FROM meeting_metadata WHERE note_id = ?',
            (note_id,)
        ).fetchone()
        return dict(row) if row else None

    @staticmethod
    def set_meeting_metadata(note_id, transcript=None, summary=None, decisions=None,
                             action_items=None, follow_ups=None, attendees=None):
        """Set meeting metadata. Transcript is immutable after first set."""
        import json
        db = get_db()

        existing = Note.get_meeting_metadata(note_id)

        if existing:
            # Transcript is IMMUTABLE - never update it
            db.execute(
                '''UPDATE meeting_metadata
                   SET summary = COALESCE(?, summary),
                       decisions = COALESCE(?, decisions),
                       action_items = COALESCE(?, action_items),
                       follow_ups = COALESCE(?, follow_ups),
                       attendees = COALESCE(?, attendees)
                   WHERE note_id = ?''',
                (summary,
                 json.dumps(decisions) if decisions else None,
                 json.dumps(action_items) if action_items else None,
                 json.dumps(follow_ups) if follow_ups else None,
                 json.dumps(attendees) if attendees else None,
                 note_id)
            )
        else:
            db.execute(
                '''INSERT INTO meeting_metadata
                   (note_id, original_transcript, summary, decisions, action_items, follow_ups, attendees)
                   VALUES (?, ?, ?, ?, ?, ?, ?)''',
                (note_id, transcript, summary,
                 json.dumps(decisions) if decisions else None,
                 json.dumps(action_items) if action_items else None,
                 json.dumps(follow_ups) if follow_ups else None,
                 json.dumps(attendees) if attendees else None)
            )
        db.commit()

    # Verdict methods for software_eval notes
    @staticmethod
    def get_verdict(note_id):
        """Get verdict for a software evaluation note."""
        db = get_db()
        row = db.execute(
            'SELECT verdict, verdict_notes FROM software_verdict WHERE note_id = ?',
            (note_id,)
        ).fetchone()
        return dict(row) if row else None

    @staticmethod
    def set_verdict(note_id, verdict, verdict_notes=None):
        """Set verdict for a software evaluation note."""
        valid_verdicts = ('usable', 'promising', 'rejected', 'needs_retest')
        if verdict not in valid_verdicts:
            raise ValueError(f"Invalid verdict: {verdict}")

        db = get_db()
        db.execute(
            '''INSERT INTO software_verdict (note_id, verdict, verdict_notes)
               VALUES (?, ?, ?)
               ON CONFLICT(note_id) DO UPDATE SET
               verdict = excluded.verdict,
               verdict_notes = excluded.verdict_notes,
               updated_at = CURRENT_TIMESTAMP''',
            (note_id, verdict, verdict_notes)
        )
        db.commit()

    # AI Metadata methods
    @staticmethod
    def set_ai_metadata(note_id, suggested_title=None, suggested_type=None,
                        type_confidence=None, categories=None, summary=None):
        """Store AI-generated metadata (suggestions only, not auto-applied)."""
        import json
        db = get_db()

        db.execute(
            '''INSERT INTO note_ai_metadata
               (note_id, suggested_title, suggested_type, type_confidence, categories, summary, processed_at)
               VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
               ON CONFLICT(note_id) DO UPDATE SET
               suggested_title = COALESCE(excluded.suggested_title, note_ai_metadata.suggested_title),
               suggested_type = COALESCE(excluded.suggested_type, note_ai_metadata.suggested_type),
               type_confidence = COALESCE(excluded.type_confidence, note_ai_metadata.type_confidence),
               categories = COALESCE(excluded.categories, note_ai_metadata.categories),
               summary = COALESCE(excluded.summary, note_ai_metadata.summary),
               processed_at = CURRENT_TIMESTAMP''',
            (note_id, suggested_title, suggested_type, type_confidence,
             json.dumps(categories) if categories else None, summary)
        )
        db.commit()

    @staticmethod
    def count(note_type=None, include_deleted=False):
        """Count notes with optional filtering."""
        db = get_db()
        query = 'SELECT COUNT(*) AS count FROM notes WHERE 1=1'
        params = []

        if not include_deleted:
            query += ' AND is_deleted = 0'

        if note_type and note_type in Note.VALID_TYPES:
            query += ' AND type = ?'
            params.append(note_type)

        row = db.execute(query, params).fetchone()
        if row is None:
            return 0
        if isinstance(row, dict):
            return row.get('count', 0)
        return row['count']
