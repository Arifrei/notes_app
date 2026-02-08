from flask import Blueprint, request, jsonify
from services.duplicate_service import DuplicateService
from models.note import Note

duplicates_bp = Blueprint('duplicates', __name__)


@duplicates_bp.route('', methods=['GET'])
def get_pending():
    """Get all pending duplicate candidates."""
    try:
        duplicates = DuplicateService.get_pending_duplicates()
        return jsonify({'duplicates': duplicates})

    except Exception as e:
        return jsonify({'error': str(e)}), 500


@duplicates_bp.route('/check', methods=['POST'])
def check_duplicates():
    """Check content for potential duplicates."""
    data = request.get_json()

    if not data or not data.get('content'):
        return jsonify({'error': 'Content is required'}), 400

    content = data['content']
    exclude_note_id = data.get('exclude_note_id')

    try:
        result = DuplicateService.check_duplicates(content, exclude_note_id)
        return jsonify(result)

    except Exception as e:
        return jsonify({'error': str(e)}), 500


@duplicates_bp.route('/<int:candidate_id>/dismiss', methods=['POST'])
def dismiss(candidate_id):
    """Dismiss a duplicate candidate."""
    try:
        DuplicateService.dismiss_duplicate(candidate_id)
        return jsonify({'success': True})

    except Exception as e:
        return jsonify({'error': str(e)}), 500


@duplicates_bp.route('/<int:candidate_id>/merge', methods=['POST'])
def merge(candidate_id):
    """Merge two notes."""
    data = request.get_json()

    if not data:
        return jsonify({'error': 'Merge parameters required'}), 400

    target_note_id = data.get('target_note_id')
    source_note_id = data.get('source_note_id')
    merge_mode = data.get('merge_mode', 'append')

    if not target_note_id or not source_note_id:
        return jsonify({'error': 'target_note_id and source_note_id required'}), 400

    try:
        merged_note = DuplicateService.merge_notes(
            target_note_id, source_note_id, merge_mode
        )
        return jsonify({'note': merged_note})

    except Exception as e:
        return jsonify({'error': str(e)}), 500


@duplicates_bp.route('/aliases/<int:note_id>', methods=['GET'])
def get_aliases(note_id):
    """Get aliases for a note."""
    try:
        aliases = DuplicateService.get_aliases(note_id)
        return jsonify({'aliases': aliases})

    except Exception as e:
        return jsonify({'error': str(e)}), 500


@duplicates_bp.route('/aliases/<int:note_id>', methods=['POST'])
def add_alias(note_id):
    """Add an alias to a note."""
    data = request.get_json()

    if not data or not data.get('alias'):
        return jsonify({'error': 'Alias is required'}), 400

    try:
        DuplicateService.add_alias(note_id, data['alias'])
        return jsonify({'success': True})

    except Exception as e:
        return jsonify({'error': str(e)}), 500
