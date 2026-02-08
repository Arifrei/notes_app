from flask import Blueprint, request, jsonify, current_app
from services.search_service import SearchService
from models.note import Note

search_bp = Blueprint('search', __name__)


@search_bp.route('', methods=['POST'])
def search_notes():
    """
    Search notes using combined strategy:
    1. Exact title match
    2. Alias match
    3. Title contains
    4. Text contains
    5. Semantic similarity
    """
    data = request.get_json()
    if not data or not data.get('query'):
        return jsonify({'error': 'Query is required'}), 400

    query = data['query']
    note_type = data.get('type')
    limit = data.get('limit', 50)

    # Check if semantic search is available
    has_openai = bool(current_app.config.get('OPENAI_API_KEY'))

    try:
        results = SearchService.search(
            query,
            note_type=note_type,
            limit=limit,
            include_semantic=has_openai
        )

        return jsonify({
            'results': results,
            'query': query,
            'total': len(results)
        })

    except Exception as e:
        # Fall back to basic search with normalized structure
        results = Note.search(query, note_type=note_type, limit=limit)
        normalized = []
        for r in results:
            normalized.append({
                'note': {
                    'id': r['id'],
                    'title': r.get('user_title') or r.get('suggested_title') or 'Untitled',
                    'type': r['type'],
                    'preview': (r.get('display_text') or r.get('raw_text') or '')[:200],
                    'updated_at': r.get('updated_at')
                },
                'score': 0.5,
                'match_type': 'text'
            })
        return jsonify({
            'results': normalized,
            'query': query,
            'total': len(normalized),
            'fallback': True
        })


@search_bp.route('/related/<int:note_id>', methods=['GET'])
def get_related(note_id):
    """Get notes related to a given note."""
    limit = request.args.get('limit', 5, type=int)

    try:
        related = SearchService.find_related_notes(note_id, limit=limit)
        return jsonify({
            'related': related,
            'note_id': note_id
        })

    except Exception as e:
        return jsonify({
            'related': [],
            'note_id': note_id,
            'error': str(e)
        })
