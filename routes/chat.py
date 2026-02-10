from flask import Blueprint, request, jsonify
from services.ai.chat_service import ChatService

chat_bp = Blueprint('chat', __name__)


@chat_bp.route('', methods=['POST'])
def chat():
    """Process a chat message."""
    data = request.get_json()

    if not data or not data.get('message'):
        return jsonify({'error': 'Message is required'}), 400

    message = data['message']
    context = data.get('context') or {}  # e.g., {'note_id': 123}

    # Backward-compatible support for top-level conversation_id
    if data.get('conversation_id') and not context.get('conversation_id'):
        context['conversation_id'] = data.get('conversation_id')

    try:
        result = ChatService.process_message(message, context)
        return jsonify(result)

    except Exception as e:
        return jsonify({
            'response': f"Sorry, something went wrong: {str(e)}",
            'action': 'error',
            'data': {'error': str(e)}
        }), 500


@chat_bp.route('/context', methods=['POST'])
def update_context():
    """Update chat context (e.g., selected note)."""
    data = request.get_json()

    # For now, just acknowledge - context is passed per-message
    return jsonify({'success': True})
