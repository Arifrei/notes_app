"""
Learning Service
Logs corrections and extracts user preferences.
"""
import json
import re
from typing import Dict, Any, List, Optional
from models.database import get_db
from flask import current_app


class LearningService:
    """Service for learning from user corrections."""

    @staticmethod
    def log_correction(
        note_id: int,
        correction_type: str,
        ai_suggestion: str,
        user_correction: str,
        context: Optional[str] = None
    ):
        """
        Log a correction for learning.

        Args:
            note_id: Note ID
            correction_type: Type ('title', 'type', 'section', 'tag', 'verdict')
            ai_suggestion: What AI suggested
            user_correction: What user chose
            context: Optional context (first 500 chars of note)
        """
        db = get_db()
        db.execute('''
            INSERT INTO correction_logs
            (note_id, correction_type, ai_suggestion, user_correction, context)
            VALUES (?, ?, ?, ?, ?)
        ''', (note_id, correction_type, ai_suggestion, user_correction, context))
        db.commit()

    @staticmethod
    def has_logged_correction(note_id: int, correction_type: str) -> bool:
        """Check whether a correction type has already been logged for a note."""
        db = get_db()
        row = db.execute(
            '''
            SELECT 1
            FROM correction_logs
            WHERE note_id = ? AND correction_type = ?
            LIMIT 1
            ''',
            (note_id, correction_type)
        ).fetchone()
        return row is not None

    @staticmethod
    def get_corrections(
        correction_type: Optional[str] = None,
        limit: int = 100
    ) -> List[Dict[str, Any]]:
        """Get logged corrections."""
        db = get_db()
        sql = 'SELECT * FROM correction_logs WHERE 1=1'
        params = []

        if correction_type:
            sql += ' AND correction_type = ?'
            params.append(correction_type)

        sql += ' ORDER BY logged_at DESC LIMIT ?'
        params.append(limit)

        rows = db.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def get_correction_count() -> int:
        """Get total number of corrections logged."""
        db = get_db()
        row = db.execute('SELECT COUNT(*) as count FROM correction_logs').fetchone()
        return row['count']

    @staticmethod
    def rebuild_preferences():
        """
        Analyze correction logs and extract user preferences.
        This rebuilds the user_preferences table.
        """
        db = get_db()

        # Clear existing preferences
        db.execute('DELETE FROM user_preferences')

        # Analyze title corrections
        title_prefs = LearningService._analyze_title_corrections()
        for pref in title_prefs:
            db.execute('''
                INSERT INTO user_preferences
                (preference_type, rule, examples, confidence)
                VALUES (?, ?, ?, ?)
            ''', ('title_style', pref['rule'], json.dumps(pref['examples']), pref['confidence']))

        # Analyze category corrections
        category_prefs = LearningService._analyze_category_corrections()
        for pref in category_prefs:
            db.execute('''
                INSERT INTO user_preferences
                (preference_type, rule, examples, confidence)
                VALUES (?, ?, ?, ?)
            ''', ('category_bias', pref['rule'], json.dumps(pref['examples']), pref['confidence']))

        # Analyze type corrections
        type_prefs = LearningService._analyze_type_corrections()
        for pref in type_prefs:
            db.execute('''
                INSERT INTO user_preferences
                (preference_type, rule, examples, confidence)
                VALUES (?, ?, ?, ?)
            ''', ('type_bias', pref['rule'], json.dumps(pref['examples']), pref['confidence']))

        # Analyze structure corrections
        structure_prefs = LearningService._analyze_section_corrections()
        for pref in structure_prefs:
            db.execute('''
                INSERT INTO user_preferences
                (preference_type, rule, examples, confidence)
                VALUES (?, ?, ?, ?)
            ''', ('structure_style', pref['rule'], json.dumps(pref['examples']), pref['confidence']))

        db.commit()

    @staticmethod
    def _analyze_title_corrections() -> List[Dict]:
        """Analyze title correction patterns."""
        corrections = LearningService.get_corrections('title', limit=200)
        if not corrections:
            return []

        preferences = []

        # Check for common patterns
        # 1. Capitalization preference
        upper_count = sum(1 for c in corrections if c['user_correction'] and c['user_correction'].isupper())
        lower_count = sum(1 for c in corrections if c['user_correction'] and c['user_correction'].islower())
        title_count = sum(1 for c in corrections if c['user_correction'] and c['user_correction'].istitle())

        total = len(corrections)
        if upper_count / total > 0.5:
            preferences.append({
                'rule': 'Prefer UPPERCASE titles',
                'examples': [c['user_correction'] for c in corrections[:3] if c['user_correction']],
                'confidence': upper_count / total
            })
        elif title_count / total > 0.5:
            preferences.append({
                'rule': 'Prefer Title Case titles',
                'examples': [c['user_correction'] for c in corrections[:3] if c['user_correction']],
                'confidence': title_count / total
            })

        # 2. Abbreviation preferences
        abbrev_kept = [c for c in corrections
                      if c['ai_suggestion'] and c['user_correction']
                      and len(c['user_correction']) < len(c['ai_suggestion'])]
        if len(abbrev_kept) > 3:
            preferences.append({
                'rule': 'Keep abbreviations short',
                'examples': [(c['ai_suggestion'], c['user_correction']) for c in abbrev_kept[:3]],
                'confidence': len(abbrev_kept) / total
            })

        return preferences

    @staticmethod
    def _analyze_category_corrections() -> List[Dict]:
        """Analyze category/tag correction patterns."""
        corrections = LearningService.get_corrections('tag', limit=200)
        if not corrections:
            return []

        preferences = []

        # Track category mappings
        mappings = {}
        for c in corrections:
            if c['ai_suggestion'] and c['user_correction']:
                key = c['ai_suggestion'].lower()
                if key not in mappings:
                    mappings[key] = []
                mappings[key].append(c['user_correction'])

        # Find consistent mappings
        for ai_cat, user_cats in mappings.items():
            if len(user_cats) >= 2:
                # Find most common user category
                from collections import Counter
                common = Counter(user_cats).most_common(1)[0]
                if common[1] >= 2:
                    preferences.append({
                        'rule': f'Prefer "{common[0]}" over "{ai_cat}"',
                        'examples': user_cats[:3],
                        'confidence': common[1] / len(user_cats)
                    })

        return preferences

    @staticmethod
    def _analyze_type_corrections() -> List[Dict]:
        """Analyze type classification correction patterns."""
        corrections = LearningService.get_corrections('type', limit=200)
        if not corrections:
            return []

        preferences = []

        # Track type corrections
        type_corrections = {}
        for c in corrections:
            if c['ai_suggestion'] and c['user_correction']:
                key = (c['ai_suggestion'], c['user_correction'])
                if key not in type_corrections:
                    type_corrections[key] = 0
                type_corrections[key] += 1

        # Find patterns
        for (ai_type, user_type), count in type_corrections.items():
            if count >= 2:
                preferences.append({
                    'rule': f'Content classified as "{ai_type}" often should be "{user_type}"',
                    'examples': [],
                    'confidence': min(count / 10, 1.0)  # Cap at 1.0
                })

        return preferences

    @staticmethod
    def _analyze_section_corrections() -> List[Dict]:
        """Analyze section/content structure corrections."""
        corrections = LearningService.get_corrections('section', limit=300)
        if not corrections:
            return []

        preferences = []
        total = len(corrections)
        if total == 0:
            return preferences

        def _markers(text: str) -> Dict[str, bool]:
            value = (text or '')
            return {
                'has_h2': '## ' in value,
                'has_h3': '### ' in value,
                'has_bullets': bool(re.search(r'^\s*[-*]\s+', value, flags=re.MULTILINE)),
            }

        heading_keep = 0
        bullet_keep = 0
        heading_remove = 0
        bullet_add = 0
        examples_heading = []
        examples_bullets = []

        for correction in corrections:
            ai_text = correction.get('ai_suggestion') or ''
            user_text = correction.get('user_correction') or ''
            ai = _markers(ai_text)
            user = _markers(user_text)

            if ai['has_h2'] and user['has_h2']:
                heading_keep += 1
                if len(examples_heading) < 3:
                    examples_heading.append((ai_text[:120], user_text[:120]))
            if ai['has_h2'] and not user['has_h2']:
                heading_remove += 1
            if user['has_bullets'] and ai['has_bullets']:
                bullet_keep += 1
                if len(examples_bullets) < 3:
                    examples_bullets.append((ai_text[:120], user_text[:120]))
            if user['has_bullets'] and not ai['has_bullets']:
                bullet_add += 1

        if heading_keep / total >= 0.5:
            preferences.append({
                'rule': 'Prefer preserving section headers when organizing notes',
                'examples': examples_heading,
                'confidence': heading_keep / total
            })
        elif heading_remove / total >= 0.5:
            preferences.append({
                'rule': 'Prefer flatter note formatting with fewer section headers',
                'examples': examples_heading,
                'confidence': heading_remove / total
            })

        bullet_signal = max(bullet_keep, bullet_add)
        if bullet_signal / total >= 0.5:
            preferences.append({
                'rule': 'Prefer bullet points for concise itemized notes',
                'examples': examples_bullets,
                'confidence': bullet_signal / total
            })

        return preferences

    @staticmethod
    def get_preferences() -> List[Dict[str, Any]]:
        """Get all user preferences."""
        db = get_db()
        rows = db.execute('''
            SELECT * FROM user_preferences
            ORDER BY confidence DESC
        ''').fetchall()

        results = []
        for row in rows:
            pref = dict(row)
            if pref.get('examples'):
                pref['examples'] = json.loads(pref['examples'])
            results.append(pref)
        return results

    @staticmethod
    def get_preferences_prompt() -> str:
        """
        Generate a prompt section from user preferences.
        Used to inject into AI prompts.
        """
        preferences = LearningService.get_preferences()
        if not preferences:
            return ""

        lines = ["User Preferences (learned from corrections):"]
        for pref in preferences:
            if pref['confidence'] >= 0.5:  # Only include high-confidence
                lines.append(f"- {pref['rule']}")

        return '\n'.join(lines)

    @staticmethod
    def should_auto_rebuild() -> bool:
        """Check if preferences should be auto-rebuilt."""
        threshold = current_app.config.get('AUTO_REBUILD_PREFERENCES_AFTER', 20)
        count = LearningService.get_correction_count()

        # Check last rebuild
        db = get_db()
        row = db.execute('''
            SELECT MAX(updated_at) as last_rebuild FROM user_preferences
        ''').fetchone()

        if not row or not row['last_rebuild']:
            return count >= threshold

        # Count corrections since last rebuild
        new_count = db.execute('''
            SELECT COUNT(*) as count FROM correction_logs
            WHERE logged_at > ?
        ''', (row['last_rebuild'],)).fetchone()['count']

        return new_count >= threshold
