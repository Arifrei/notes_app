import json
from flask import Blueprint, request, jsonify
from models.database import get_db
from models.note import Note
from collections import Counter

collections_bp = Blueprint('collections', __name__)


@collections_bp.route('', methods=['GET'])
def get_collections():
    """Get all collections."""
    db = get_db()
    rows = db.execute('''
        SELECT c.*,
               (SELECT COUNT(*) FROM note_collections nc WHERE nc.collection_id = c.id) as note_count
        FROM collections c
        ORDER BY c.updated_at DESC
    ''').fetchall()

    return jsonify({
        'collections': [dict(row) for row in rows]
    })


@collections_bp.route('', methods=['POST'])
def create_collection():
    """Create a new collection."""
    data = request.get_json()

    if not data or not data.get('name'):
        return jsonify({'error': 'Name is required'}), 400

    db = get_db()
    cursor = db.execute('''
        INSERT INTO collections (name, description, filter_type, filter_tags, is_system_suggested)
        VALUES (?, ?, ?, ?, ?)
    ''', (
        data['name'],
        data.get('description'),
        data.get('filter_type'),
        data.get('filter_tags'),
        data.get('is_system_suggested', 0)
    ))
    db.commit()

    collection_id = cursor.lastrowid
    row = db.execute('SELECT * FROM collections WHERE id = ?', (collection_id,)).fetchone()

    return jsonify({'collection': dict(row)}), 201


@collections_bp.route('/<int:collection_id>', methods=['GET'])
def get_collection(collection_id):
    """Get a single collection with its notes."""
    db = get_db()

    # Get collection
    collection = db.execute(
        'SELECT * FROM collections WHERE id = ?', (collection_id,)
    ).fetchone()

    if not collection:
        return jsonify({'error': 'Collection not found'}), 404

    # Get notes in collection
    notes = db.execute('''
        SELECT n.* FROM notes n
        JOIN note_collections nc ON n.id = nc.note_id
        WHERE nc.collection_id = ? AND n.is_deleted = 0
        ORDER BY nc.added_at DESC
    ''', (collection_id,)).fetchall()

    return jsonify({
        'collection': dict(collection),
        'notes': [dict(n) for n in notes]
    })


@collections_bp.route('/<int:collection_id>', methods=['PUT'])
def update_collection(collection_id):
    """Update a collection."""
    data = request.get_json()
    if not data:
        return jsonify({'error': 'No data provided'}), 400

    db = get_db()

    # Check exists
    existing = db.execute(
        'SELECT id FROM collections WHERE id = ?', (collection_id,)
    ).fetchone()

    if not existing:
        return jsonify({'error': 'Collection not found'}), 404

    # Build update
    updates = []
    params = []

    if 'name' in data:
        updates.append('name = ?')
        params.append(data['name'])
    if 'description' in data:
        updates.append('description = ?')
        params.append(data['description'])
    if 'filter_type' in data:
        updates.append('filter_type = ?')
        params.append(data['filter_type'])
    if 'filter_tags' in data:
        updates.append('filter_tags = ?')
        params.append(data['filter_tags'])

    if updates:
        updates.append('updated_at = CURRENT_TIMESTAMP')
        params.append(collection_id)
        db.execute(
            f'UPDATE collections SET {", ".join(updates)} WHERE id = ?',
            params
        )
        db.commit()

    row = db.execute('SELECT * FROM collections WHERE id = ?', (collection_id,)).fetchone()
    return jsonify({'collection': dict(row)})


@collections_bp.route('/<int:collection_id>', methods=['DELETE'])
def delete_collection(collection_id):
    """Delete a collection (does not delete notes)."""
    db = get_db()

    db.execute('DELETE FROM note_collections WHERE collection_id = ?', (collection_id,))
    db.execute('DELETE FROM collections WHERE id = ?', (collection_id,))
    db.commit()

    return jsonify({'success': True})


@collections_bp.route('/<int:collection_id>/accept', methods=['POST'])
def accept_collection(collection_id):
    """Accept a system-suggested collection."""
    db = get_db()

    db.execute('''
        UPDATE collections
        SET is_accepted = 1, updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
    ''', (collection_id,))
    db.commit()

    return jsonify({'success': True})


@collections_bp.route('/<int:collection_id>/dismiss', methods=['POST'])
def dismiss_collection(collection_id):
    """Dismiss a system-suggested collection."""
    db = get_db()

    db.execute('DELETE FROM collections WHERE id = ? AND is_system_suggested = 1', (collection_id,))
    db.commit()

    return jsonify({'success': True})


@collections_bp.route('/<int:collection_id>/notes', methods=['POST'])
def add_note_to_collection(collection_id):
    """Add a note to a collection."""
    data = request.get_json()

    if not data or not data.get('note_id'):
        return jsonify({'error': 'note_id is required'}), 400

    note_id = data['note_id']

    # Verify note exists
    note = Note.get_by_id(note_id)
    if not note:
        return jsonify({'error': 'Note not found'}), 404

    db = get_db()

    # Check if already in collection
    existing = db.execute(
        'SELECT 1 FROM note_collections WHERE note_id = ? AND collection_id = ?',
        (note_id, collection_id)
    ).fetchone()

    if existing:
        return jsonify({'error': 'Note already in collection'}), 400

    db.execute(
        'INSERT INTO note_collections (note_id, collection_id) VALUES (?, ?)',
        (note_id, collection_id)
    )
    db.commit()

    return jsonify({'success': True})


@collections_bp.route('/<int:collection_id>/notes/<int:note_id>', methods=['DELETE'])
def remove_note_from_collection(collection_id, note_id):
    """Remove a note from a collection."""
    db = get_db()

    db.execute(
        'DELETE FROM note_collections WHERE note_id = ? AND collection_id = ?',
        (note_id, collection_id)
    )
    db.commit()

    return jsonify({'success': True})


@collections_bp.route('/suggestions', methods=['GET'])
def get_suggestions():
    """
    Get AI-suggested collections based on note clustering.
    Suggestions are based on:
    1. Note type clusters (if enough notes of same type)
    2. Category clusters (from AI metadata)
    3. Verdict clusters for software notes
    """
    db = get_db()
    suggestions = []

    # Get existing suggestions/collections to avoid duplicates
    existing = db.execute('''
        SELECT name FROM collections
    ''').fetchall()
    existing_names = {row['name'].lower() for row in existing}

    # 1. Suggest collections by note type (if >= 3 notes)
    type_counts = db.execute('''
        SELECT type, COUNT(*) as count
        FROM notes
        WHERE is_deleted = 0
        GROUP BY type
        HAVING count >= 3
    ''').fetchall()

    type_names = {
        'software_eval': 'Software Evaluations',
        'meeting': 'Meeting Notes',
        'general': 'General Notes'
    }

    for row in type_counts:
        name = type_names.get(row['type'], row['type'].title())
        if name.lower() not in existing_names:
            suggestions.append({
                'name': name,
                'description': f'All {row["type"]} notes',
                'filter_type': row['type'],
                'filter_tags': None,
                'note_count': row['count'],
                'reason': f'You have {row["count"]} {row["type"]} notes'
            })

    # 2. Suggest collections by categories (from AI metadata)
    category_rows = db.execute('''
        SELECT m.categories
        FROM note_ai_metadata m
        JOIN notes n ON m.note_id = n.id
        WHERE n.is_deleted = 0 AND m.categories IS NOT NULL
    ''').fetchall()

    # Count category occurrences
    category_counts = Counter()
    for row in category_rows:
        if row['categories']:
            try:
                categories = json.loads(row['categories'])
                if isinstance(categories, list):
                    for cat in categories:
                        if cat:
                            category_counts[cat] += 1
            except (json.JSONDecodeError, TypeError):
                pass

    # Suggest collections for categories with >= 2 notes
    for category, count in category_counts.most_common(10):
        if count >= 2 and category.lower() not in existing_names:
            suggestions.append({
                'name': category,
                'description': f'Notes categorized as {category}',
                'filter_type': None,
                'filter_tags': json.dumps([category]),
                'note_count': count,
                'reason': f'{count} notes in this category'
            })

    # 3. Suggest collections by software verdict (if >= 2 notes per verdict)
    verdict_counts = db.execute('''
        SELECT v.verdict, COUNT(*) as count
        FROM software_verdict v
        JOIN notes n ON v.note_id = n.id
        WHERE n.is_deleted = 0
        GROUP BY v.verdict
        HAVING count >= 2
    ''').fetchall()

    verdict_names = {
        'usable': 'Usable Software',
        'promising': 'Promising Software',
        'rejected': 'Rejected Software',
        'needs_retest': 'Software to Retest'
    }

    for row in verdict_counts:
        name = verdict_names.get(row['verdict'], row['verdict'].title())
        if name.lower() not in existing_names:
            suggestions.append({
                'name': name,
                'description': f'Software evaluated as {row["verdict"]}',
                'filter_type': 'software_eval',
                'filter_tags': json.dumps([f'verdict:{row["verdict"]}']),
                'note_count': row['count'],
                'reason': f'{row["count"]} software notes with this verdict'
            })

    # Sort by note count (most notes first)
    suggestions.sort(key=lambda x: x['note_count'], reverse=True)

    return jsonify({
        'suggestions': suggestions[:10]  # Limit to top 10 suggestions
    })
