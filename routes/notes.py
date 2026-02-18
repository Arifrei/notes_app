from flask import Blueprint, request, jsonify, current_app
from models.note import Note
from services.note_service import NoteService
from services.version_service import VersionService
from services.ai.cleanup_service import generate_cleanup_preview
from services.ai.meeting_processor import process_meeting_note, generate_meeting_display_text
from services.learning_service import LearningService

notes_bp = Blueprint('notes', __name__)


def _serialize_sections_for_learning(sections):
    """Convert section rows to a compact markdown snapshot for preference learning."""
    blocks = []
    for section in sections or []:
        title = (
            section.get('section_title')
            or section.get('title')
            or section.get('section_type')
            or section.get('type')
            or 'Section'
        )
        content = (section.get('content') or '').strip()
        if content:
            blocks.append(f"## {title}\n{content}")
    return '\n\n'.join(blocks)


@notes_bp.route('', methods=['GET'])
def get_notes():
    """Get all notes with optional filtering."""
    note_type = request.args.get('type')
    limit = request.args.get('limit', 100, type=int)
    offset = request.args.get('offset', 0, type=int)
    sort_by = request.args.get('sort_by', 'updated_at')
    sort_order = request.args.get('sort_order', 'desc')

    notes = Note.get_all(
        note_type=note_type,
        limit=limit,
        offset=offset,
        sort_by=sort_by,
        sort_order=sort_order
    )

    return jsonify({
        'notes': notes,
        'total': Note.count(note_type=note_type)
    })


@notes_bp.route('', methods=['POST'])
def create_note():
    """Create a new note with AI processing."""
    data = request.get_json()

    if not data:
        return jsonify({'error': 'Request body required'}), 400

    content = data.get('content', '')  # Allow empty string
    note_type = data.get('type')
    title = data.get('title')
    skip_ai = data.get('skip_ai', False)

    # Auto-skip AI for empty or trivial content
    content_stripped = content.strip()
    if not content_stripped or content_stripped == '# New Note':
        skip_ai = True

    try:
        # Check if OpenAI is configured
        if not current_app.config.get('OPENAI_API_KEY'):
            skip_ai = True

        result = NoteService.create_note(
            content=content,
            note_type=note_type,
            title=title,
            skip_ai=skip_ai
        )

        if result['status'] == 'duplicate_detected':
            return jsonify({
                'status': 'duplicate_detected',
                'duplicates': result['duplicates'],
                'message': 'Potential duplicate notes found'
            }), 409  # Conflict

        return jsonify({
            'note': result['note'],
            'classification': result.get('classification')
        }), 201

    except Exception as e:
        return jsonify({'error': str(e)}), 500


@notes_bp.route('/<int:note_id>', methods=['GET'])
def get_note(note_id):
    """Get a single note by ID with all metadata."""
    note = Note.get_by_id(note_id)
    if not note:
        return jsonify({'error': 'Note not found'}), 404
    return jsonify({'note': note})


@notes_bp.route('/<int:note_id>', methods=['PUT'])
def update_note(note_id):
    """Update a note."""
    data = request.get_json()
    if not data:
        return jsonify({'error': 'No data provided'}), 400

    note = Note.get_by_id(note_id)
    if not note:
        return jsonify({'error': 'Note not found'}), 404

    # Track changes for learning
    old_title = note.get('user_title')
    old_type = note.get('type')

    try:
        updated_note = NoteService.update_note(
            note_id,
            title=data.get('title'),
            content=data.get('content'),
            note_type=data.get('type'),
            regenerate_embeddings=data.get('regenerate_embeddings', True)
        )

        # Log corrections for learning
        if data.get('title') and note.get('suggested_title'):
            if data['title'] != note['suggested_title']:
                LearningService.log_correction(
                    note_id, 'title',
                    note['suggested_title'],
                    data['title'],
                    note.get('raw_text', '')[:500]
                )

        if data.get('type') and old_type != data['type']:
            LearningService.log_correction(
                note_id, 'type',
                old_type,
                data['type'],
                note.get('raw_text', '')[:500]
            )

        new_content = data.get('content')
        if (
            isinstance(new_content, str)
            and note.get('type') == 'software_eval'
            and note.get('sections')
            and new_content.strip()
            and not LearningService.has_logged_correction(note_id, 'section')
        ):
            ai_snapshot = _serialize_sections_for_learning(note.get('sections'))
            if ai_snapshot and ai_snapshot.strip() != new_content.strip():
                LearningService.log_correction(
                    note_id,
                    'section',
                    ai_snapshot[:4000],
                    new_content[:4000],
                    note.get('raw_text', '')[:500]
                )

        # Check if we should auto-rebuild preferences
        if LearningService.should_auto_rebuild():
            LearningService.rebuild_preferences()

        return jsonify({'note': updated_note})

    except ValueError as e:
        return jsonify({'error': str(e)}), 400


@notes_bp.route('/<int:note_id>', methods=['DELETE'])
def delete_note(note_id):
    """Soft delete a note."""
    note = Note.get_by_id(note_id)
    if not note:
        return jsonify({'error': 'Note not found'}), 404

    Note.delete(note_id)
    return jsonify({'success': True})


@notes_bp.route('/<int:note_id>/restore', methods=['POST'])
def restore_note(note_id):
    """Restore a deleted note."""
    note = Note.get_by_id(note_id, include_deleted=True)
    if not note:
        return jsonify({'error': 'Note not found'}), 404

    Note.restore(note_id)
    return jsonify({'success': True})


@notes_bp.route('/<int:note_id>/verdict', methods=['PUT'])
def set_verdict(note_id):
    """Set verdict for a software evaluation note."""
    data = request.get_json()
    if not data or not data.get('verdict'):
        return jsonify({'error': 'Verdict is required'}), 400

    note = Note.get_by_id(note_id)
    if not note:
        return jsonify({'error': 'Note not found'}), 404

    if note['type'] != 'software_eval':
        return jsonify({'error': 'Verdict only applies to software evaluation notes'}), 400

    try:
        Note.set_verdict(note_id, data['verdict'], data.get('verdict_notes'))
        updated_note = Note.get_by_id(note_id)
        return jsonify({'note': updated_note})
    except ValueError as e:
        return jsonify({'error': str(e)}), 400


@notes_bp.route('/<int:note_id>/sections', methods=['GET'])
def get_sections(note_id):
    """Get sections for a software evaluation note."""
    note = Note.get_by_id(note_id)
    if not note:
        return jsonify({'error': 'Note not found'}), 404

    sections = Note.get_sections(note_id)
    return jsonify({'sections': sections})


@notes_bp.route('/<int:note_id>/line-classification', methods=['GET'])
def get_line_classification(note_id):
    """Get per-line classification for a software note."""
    note = Note.get_by_id(note_id)
    if not note:
        return jsonify({'error': 'Note not found'}), 404

    if note['type'] != 'software_eval':
        return jsonify({'error': 'Line classification only applies to software notes'}), 400

    lines = Note.get_line_classification(note_id)
    return jsonify({'line_classification': lines})


@notes_bp.route('/<int:note_id>/sections/<section_type>', methods=['PUT'])
def update_section(note_id, section_type):
    """Update a specific section."""
    data = request.get_json()
    if not data or 'content' not in data:
        return jsonify({'error': 'Content is required'}), 400

    note = Note.get_by_id(note_id)
    if not note:
        return jsonify({'error': 'Note not found'}), 404

    # Save version before section update
    VersionService.save_version(note_id, 'user_edit', f'Section {section_type} updated')

    before = next((s for s in Note.get_sections(note_id) if s.get('section_type') == section_type), None)
    before_content = (before or {}).get('content', '')

    Note.update_section(note_id, section_type, data['content'])

    after_content = (data.get('content') or '').strip()
    if after_content and before_content.strip() != after_content:
        LearningService.log_correction(
            note_id,
            'section',
            before_content[:4000],
            after_content[:4000],
            f'section:{section_type}'
        )

    if LearningService.should_auto_rebuild():
        LearningService.rebuild_preferences()

    return jsonify({'success': True})


@notes_bp.route('/<int:note_id>/cleanup', methods=['POST'])
def generate_cleanup(note_id):
    """Generate AI cleanup preview."""
    note = Note.get_by_id(note_id)
    if not note:
        return jsonify({'error': 'Note not found'}), 404

    text = note.get('display_text') or note.get('raw_text', '')

    try:
        preview = generate_cleanup_preview(text, note.get('type', 'general'))
        return jsonify(preview)

    except Exception as e:
        return jsonify({'error': str(e)}), 500


@notes_bp.route('/<int:note_id>/apply-cleanup', methods=['POST'])
def apply_cleanup(note_id):
    """Apply AI cleanup to a note."""
    data = request.get_json()
    if not data or not data.get('cleaned_text'):
        return jsonify({'error': 'cleaned_text is required'}), 400

    note = Note.get_by_id(note_id)
    if not note:
        return jsonify({'error': 'Note not found'}), 404

    # Save version before cleanup
    VersionService.save_version(note_id, 'ai_cleanup', 'AI cleanup applied')

    # Apply cleanup
    Note.update(note_id, display_text=data['cleaned_text'])

    return jsonify({'note': Note.get_by_id(note_id)})


@notes_bp.route('/<int:note_id>/versions', methods=['GET'])
def get_versions(note_id):
    """Get version history for a note."""
    note = Note.get_by_id(note_id)
    if not note:
        return jsonify({'error': 'Note not found'}), 404

    versions = VersionService.get_versions(note_id)
    return jsonify({'versions': versions})


@notes_bp.route('/<int:note_id>/restore/<int:version_number>', methods=['POST'])
def restore_version(note_id, version_number):
    """Restore a note to a previous version."""
    note = Note.get_by_id(note_id)
    if not note:
        return jsonify({'error': 'Note not found'}), 404

    try:
        restored = VersionService.restore_version(note_id, version_number)
        return jsonify({'note': restored})

    except ValueError as e:
        return jsonify({'error': str(e)}), 400


@notes_bp.route('/<int:note_id>/reprocess', methods=['POST'])
def reprocess_note(note_id):
    """Re-run AI processing on a note."""
    note = Note.get_by_id(note_id)
    if not note:
        return jsonify({'error': 'Note not found'}), 404

    try:
        result = NoteService.reprocess_note(note_id)
        return jsonify({'note': result})

    except Exception as e:
        return jsonify({'error': str(e)}), 500


@notes_bp.route('/<int:note_id>/accept-title', methods=['POST'])
def accept_title(note_id):
    """Accept the AI-suggested title."""
    try:
        result = NoteService.accept_suggested_title(note_id)
        return jsonify({'note': result})

    except ValueError as e:
        return jsonify({'error': str(e)}), 400


@notes_bp.route('/<int:note_id>/regenerate-summary', methods=['POST'])
def regenerate_summary(note_id):
    """Regenerate the summary for a meeting note (creates a version)."""
    note = Note.get_by_id(note_id)
    if not note:
        return jsonify({'error': 'Note not found'}), 404

    if note['type'] != 'meeting':
        return jsonify({'error': 'Summary regeneration only applies to meeting notes'}), 400

    try:
        # Get meeting metadata for transcript
        meeting = Note.get_meeting_metadata(note_id)
        if not meeting:
            return jsonify({'error': 'No meeting metadata found'}), 404

        # Save version before regeneration
        VersionService.save_version(note_id, 'summary_regen', 'Summary regenerated')

        # Get the raw text or transcript
        text = meeting.get('original_transcript') or note.get('raw_text', '')

        # Re-process the meeting note
        result = process_meeting_note(text, is_transcript=bool(meeting.get('original_transcript')))

        # Update meeting metadata with new summary
        import json
        Note.set_meeting_metadata(
            note_id,
            summary=result.get('summary'),
            decisions=result.get('decisions'),
            action_items=result.get('action_items'),
            follow_ups=result.get('follow_ups'),
            attendees=result.get('attendees')
        )

        # Update display text
        display_text = generate_meeting_display_text(
            result,
            include_transcript=False,
            transcript=meeting.get('original_transcript')
        )
        Note.update(note_id, display_text=display_text)

        return jsonify({
            'note': Note.get_by_id(note_id),
            'summary': result.get('summary')
        })

    except Exception as e:
        return jsonify({'error': str(e)}), 500


@notes_bp.route('/<int:note_id>/transcript', methods=['GET'])
def get_transcript(note_id):
    """Get the immutable transcript for a meeting note."""
    note = Note.get_by_id(note_id)
    if not note:
        return jsonify({'error': 'Note not found'}), 404

    if note['type'] != 'meeting':
        return jsonify({'error': 'Transcript only available for meeting notes'}), 400

    meeting = Note.get_meeting_metadata(note_id)
    if not meeting:
        return jsonify({'error': 'No meeting metadata found'}), 404

    return jsonify({
        'transcript': meeting.get('original_transcript'),
        'note_id': note_id
    })
