from flask import Blueprint, jsonify
from services.learning_service import LearningService

learning_bp = Blueprint('learning', __name__)


@learning_bp.route('/rebuild-preferences', methods=['POST'])
def rebuild_preferences():
    """Manually trigger preference extraction from correction logs."""
    try:
        LearningService.rebuild_preferences()
        preferences = LearningService.get_preferences()

        return jsonify({
            'success': True,
            'message': 'Preferences rebuilt successfully',
            'preferences_count': len(preferences),
            'preferences': preferences
        })

    except Exception as e:
        return jsonify({'error': str(e)}), 500


@learning_bp.route('/preferences', methods=['GET'])
def get_preferences():
    """Get current user preferences."""
    preferences = LearningService.get_preferences()
    return jsonify({
        'preferences': preferences,
        'count': len(preferences)
    })


@learning_bp.route('/corrections', methods=['GET'])
def get_corrections():
    """Get logged corrections."""
    corrections = LearningService.get_corrections(limit=100)
    return jsonify({
        'corrections': corrections,
        'count': len(corrections),
        'total': LearningService.get_correction_count()
    })


@learning_bp.route('/status', methods=['GET'])
def get_status():
    """Get learning system status."""
    correction_count = LearningService.get_correction_count()
    preferences = LearningService.get_preferences()
    should_rebuild = LearningService.should_auto_rebuild()

    return jsonify({
        'correction_count': correction_count,
        'preferences_count': len(preferences),
        'should_rebuild': should_rebuild,
        'preferences_prompt': LearningService.get_preferences_prompt()
    })
