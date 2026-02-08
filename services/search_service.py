"""
Search Service
Combined search with exact match, alias, and semantic similarity.
"""
from typing import List, Dict, Any, Optional
from models.note import Note
from models.database import get_db
from services.embedding_service import EmbeddingService
from services.ai.openai_client import embed


class SearchService:
    """Service for searching notes."""

    @staticmethod
    def search(
        query: str,
        note_type: Optional[str] = None,
        limit: int = 50,
        include_semantic: bool = True
    ) -> List[Dict[str, Any]]:
        """
        Search notes using combined strategy:
        1. Exact title match (score: 1.0)
        2. Alias match (score: 0.95)
        3. Title contains (score: 0.9)
        4. Text contains (score: 0.8)
        5. Semantic similarity (score: varies)

        Args:
            query: Search query
            note_type: Optional filter by note type
            limit: Maximum results
            include_semantic: Whether to include semantic search

        Returns:
            List of notes with scores and match types
        """
        if not query or not query.strip():
            return []

        query = query.strip()
        query_lower = query.lower()
        results = {}  # note_id -> result dict

        # 1. Exact title match
        exact_matches = SearchService._search_exact_title(query, note_type)
        for note in exact_matches:
            results[note['id']] = {
                **note,
                'score': 1.0,
                'match_type': 'exact_title'
            }

        # 2. Alias match
        alias_matches = SearchService._search_aliases(query, note_type)
        for note in alias_matches:
            if note['id'] not in results:
                results[note['id']] = {
                    **note,
                    'score': 0.95,
                    'match_type': 'alias'
                }

        # 3. Title contains
        title_matches = SearchService._search_title_contains(query, note_type)
        for note in title_matches:
            if note['id'] not in results:
                results[note['id']] = {
                    **note,
                    'score': 0.9,
                    'match_type': 'title_contains'
                }

        # 4. Text contains
        text_matches = Note.search(query, note_type=note_type, limit=limit)
        for note in text_matches:
            if note['id'] not in results:
                results[note['id']] = {
                    **note,
                    'score': 0.8,
                    'match_type': 'text_match'
                }

        # 5. Semantic search
        if include_semantic and len(results) < limit:
            try:
                semantic_matches = SearchService._search_semantic(
                    query,
                    exclude_ids=list(results.keys()),
                    limit=limit - len(results)
                )
                for note_id, score, match_type in semantic_matches:
                    if note_id not in results:
                        note = Note.get_by_id(note_id)
                        if note:
                            results[note_id] = {
                                **note,
                                'score': score,
                                'match_type': f'semantic_{match_type}'
                            }
            except Exception as e:
                print(f"Semantic search error: {e}")

        # Sort by score and limit
        sorted_results = sorted(results.values(), key=lambda x: x['score'], reverse=True)
        return sorted_results[:limit]

    @staticmethod
    def _search_exact_title(query: str, note_type: Optional[str] = None) -> List[Dict]:
        """Find notes with exact title match (case-insensitive)."""
        db = get_db()
        sql = '''
            SELECT n.*, m.suggested_title
            FROM notes n
            LEFT JOIN note_ai_metadata m ON n.id = m.note_id
            WHERE n.is_deleted = 0
            AND (LOWER(n.user_title) = LOWER(?) OR LOWER(m.suggested_title) = LOWER(?))
        '''
        params = [query, query]

        if note_type:
            sql += ' AND n.type = ?'
            params.append(note_type)

        rows = db.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def _search_aliases(query: str, note_type: Optional[str] = None) -> List[Dict]:
        """Find notes by alias match."""
        db = get_db()
        sql = '''
            SELECT DISTINCT n.*
            FROM notes n
            JOIN note_aliases a ON n.id = a.note_id
            WHERE n.is_deleted = 0
            AND LOWER(a.alias) = LOWER(?)
        '''
        params = [query]

        if note_type:
            sql += ' AND n.type = ?'
            params.append(note_type)

        rows = db.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def _search_title_contains(query: str, note_type: Optional[str] = None) -> List[Dict]:
        """Find notes where title contains query."""
        db = get_db()
        sql = '''
            SELECT n.*, m.suggested_title
            FROM notes n
            LEFT JOIN note_ai_metadata m ON n.id = m.note_id
            WHERE n.is_deleted = 0
            AND (n.user_title LIKE ? OR m.suggested_title LIKE ?)
        '''
        params = [f'%{query}%', f'%{query}%']

        if note_type:
            sql += ' AND n.type = ?'
            params.append(note_type)

        rows = db.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def _search_semantic(
        query: str,
        exclude_ids: List[int] = None,
        limit: int = 20,
        threshold: float = 0.5
    ) -> List[tuple]:
        """
        Search using embedding similarity.

        Returns:
            List of (note_id, score, embedding_type) tuples
        """
        # Generate query embedding
        query_embedding = embed(query)

        # Find similar notes
        results = EmbeddingService.find_similar(
            query_embedding,
            exclude_note_ids=exclude_ids,
            threshold=threshold,
            limit=limit
        )

        return results

    @staticmethod
    def find_related_notes(note_id: int, limit: int = 5) -> List[Dict[str, Any]]:
        """
        Find notes related to a given note.

        Args:
            note_id: The source note ID
            limit: Maximum related notes to return

        Returns:
            List of related notes with similarity scores
        """
        # Get note's embeddings
        embeddings = EmbeddingService.get_all_for_note(note_id)
        if not embeddings:
            return []

        # Use the display or raw embedding
        source_embedding = None
        for emb in embeddings:
            if emb['type'] == 'display':
                source_embedding = emb['vector']
                break
            elif emb['type'] == 'raw':
                source_embedding = emb['vector']

        if source_embedding is None:
            return []

        # Find similar
        results = EmbeddingService.find_similar(
            source_embedding.tolist(),
            exclude_note_ids=[note_id],
            threshold=0.5,
            limit=limit
        )

        # Get full note data
        related = []
        for nid, score, emb_type in results:
            note = Note.get_by_id(nid)
            if note:
                related.append({
                    **note,
                    'similarity_score': score
                })

        return related
