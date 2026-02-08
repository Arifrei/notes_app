"""
Embedding Service
Handles vector storage in SQLite and similarity search using numpy.
"""
import hashlib
import numpy as np
from typing import List, Tuple, Optional
from models.database import get_db


class EmbeddingService:
    """
    Service for managing embeddings stored as BLOBs in SQLite.
    Uses numpy for cosine similarity calculations in memory.
    """

    @staticmethod
    def _serialize_vector(vector: List[float]) -> bytes:
        """Convert vector to bytes for storage."""
        return np.array(vector, dtype=np.float32).tobytes()

    @staticmethod
    def _deserialize_vector(blob: bytes) -> np.ndarray:
        """Convert bytes back to numpy array."""
        return np.frombuffer(blob, dtype=np.float32)

    @staticmethod
    def _hash_text(text: str) -> str:
        """Generate SHA256 hash of text for cache invalidation."""
        return hashlib.sha256(text.encode('utf-8')).hexdigest()

    @staticmethod
    def store(note_id: int, embedding_type: str, vector: List[float], text: str):
        """
        Store an embedding for a note.

        Args:
            note_id: The note ID
            embedding_type: Type of embedding ('raw', 'display', 'title', 'section_*')
            vector: The embedding vector
            text: Original text (for hash-based cache invalidation)
        """
        db = get_db()
        blob = EmbeddingService._serialize_vector(vector)
        text_hash = EmbeddingService._hash_text(text)

        db.execute('''
            INSERT INTO embeddings (note_id, embedding_type, vector, text_hash)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(note_id, embedding_type) DO UPDATE SET
            vector = excluded.vector,
            text_hash = excluded.text_hash,
            created_at = CURRENT_TIMESTAMP
        ''', (note_id, embedding_type, blob, text_hash))
        db.commit()

    @staticmethod
    def get(note_id: int, embedding_type: str) -> Optional[np.ndarray]:
        """
        Get an embedding for a note.

        Returns:
            numpy array or None if not found
        """
        db = get_db()
        row = db.execute('''
            SELECT vector FROM embeddings
            WHERE note_id = ? AND embedding_type = ?
        ''', (note_id, embedding_type)).fetchone()

        if row:
            return EmbeddingService._deserialize_vector(row['vector'])
        return None

    @staticmethod
    def get_all_for_note(note_id: int) -> List[dict]:
        """Get all embeddings for a note."""
        db = get_db()
        rows = db.execute('''
            SELECT embedding_type, vector, text_hash, created_at
            FROM embeddings WHERE note_id = ?
        ''', (note_id,)).fetchall()

        return [{
            'type': row['embedding_type'],
            'vector': EmbeddingService._deserialize_vector(row['vector']),
            'text_hash': row['text_hash'],
            'created_at': row['created_at']
        } for row in rows]

    @staticmethod
    def delete(note_id: int, embedding_type: Optional[str] = None):
        """Delete embeddings for a note (optionally by type)."""
        db = get_db()
        if embedding_type:
            db.execute('DELETE FROM embeddings WHERE note_id = ? AND embedding_type = ?',
                      (note_id, embedding_type))
        else:
            db.execute('DELETE FROM embeddings WHERE note_id = ?', (note_id,))
        db.commit()

    @staticmethod
    def needs_update(note_id: int, embedding_type: str, text: str) -> bool:
        """
        Check if an embedding needs to be regenerated.

        Returns:
            True if text has changed or embedding doesn't exist
        """
        db = get_db()
        row = db.execute('''
            SELECT text_hash FROM embeddings
            WHERE note_id = ? AND embedding_type = ?
        ''', (note_id, embedding_type)).fetchone()

        if not row:
            return True

        current_hash = EmbeddingService._hash_text(text)
        return row['text_hash'] != current_hash

    @staticmethod
    def cosine_similarity(vec1: np.ndarray, vec2: np.ndarray) -> float:
        """Calculate cosine similarity between two vectors."""
        dot_product = np.dot(vec1, vec2)
        norm1 = np.linalg.norm(vec1)
        norm2 = np.linalg.norm(vec2)

        if norm1 == 0 or norm2 == 0:
            return 0.0

        return float(dot_product / (norm1 * norm2))

    @staticmethod
    def find_similar(
        query_vector: List[float],
        embedding_types: Optional[List[str]] = None,
        exclude_note_ids: Optional[List[int]] = None,
        threshold: float = 0.5,
        limit: int = 20
    ) -> List[Tuple[int, float, str]]:
        """
        Find notes with similar embeddings.

        Args:
            query_vector: The query embedding vector
            embedding_types: Filter by embedding types (default: all)
            exclude_note_ids: Note IDs to exclude from results
            threshold: Minimum similarity score
            limit: Maximum results to return

        Returns:
            List of (note_id, similarity_score, embedding_type) tuples, sorted by score descending
        """
        db = get_db()
        query_vec = np.array(query_vector, dtype=np.float32)

        # Build query
        sql = '''
            SELECT e.note_id, e.embedding_type, e.vector, n.is_deleted
            FROM embeddings e
            JOIN notes n ON e.note_id = n.id
            WHERE n.is_deleted = 0
        '''
        params = []

        if embedding_types:
            placeholders = ','.join(['?' for _ in embedding_types])
            sql += f' AND e.embedding_type IN ({placeholders})'
            params.extend(embedding_types)

        if exclude_note_ids:
            placeholders = ','.join(['?' for _ in exclude_note_ids])
            sql += f' AND e.note_id NOT IN ({placeholders})'
            params.extend(exclude_note_ids)

        rows = db.execute(sql, params).fetchall()

        # Calculate similarities in memory
        results = []
        for row in rows:
            vec = EmbeddingService._deserialize_vector(row['vector'])
            similarity = EmbeddingService.cosine_similarity(query_vec, vec)

            if similarity >= threshold:
                results.append((row['note_id'], similarity, row['embedding_type']))

        # Sort by similarity descending and limit
        results.sort(key=lambda x: x[1], reverse=True)
        return results[:limit]

    @staticmethod
    def find_duplicates(
        query_vector: List[float],
        high_threshold: float = 0.85,
        medium_threshold: float = 0.75,
        exclude_note_ids: Optional[List[int]] = None,
        limit: int = 5
    ) -> dict:
        """
        Find potential duplicate notes.

        Returns:
            {
                'high': [(note_id, score), ...],  # >= high_threshold
                'medium': [(note_id, score), ...],  # >= medium_threshold, < high
                'highest_score': float
            }
        """
        results = EmbeddingService.find_similar(
            query_vector,
            embedding_types=['raw', 'display'],
            exclude_note_ids=exclude_note_ids,
            threshold=medium_threshold,
            limit=limit
        )

        high = []
        medium = []
        highest_score = 0.0

        # Deduplicate by note_id (keep highest score)
        seen = {}
        for note_id, score, _ in results:
            if note_id not in seen or score > seen[note_id]:
                seen[note_id] = score

        for note_id, score in seen.items():
            if score > highest_score:
                highest_score = score

            if score >= high_threshold:
                high.append((note_id, score))
            else:
                medium.append((note_id, score))

        return {
            'high': sorted(high, key=lambda x: x[1], reverse=True),
            'medium': sorted(medium, key=lambda x: x[1], reverse=True),
            'highest_score': highest_score
        }
