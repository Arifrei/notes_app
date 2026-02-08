"""
General Note Processor
Minimal processing for general notes.
"""
from typing import Dict, Any
from .openai_client import chat_json
from .preferences import enhance_prompt_with_preferences

TITLE_SUGGESTION_PROMPT = """Suggest a brief title for this note (max 6 words).

Note content:
\"\"\"
{text}
\"\"\"

Respond with JSON:
{{
    "suggested_title": "Brief descriptive title",
    "tags": ["tag1", "tag2"]
}}"""


def process_general_note(text: str) -> Dict[str, Any]:
    """
    Process a general note with minimal AI intervention.
    Only suggests a title and tags, does not restructure content.

    Args:
        text: The raw note content

    Returns:
        {
            'suggested_title': str | None,
            'tags': [str, ...]
        }
    """
    if not text or not text.strip():
        return {
            'suggested_title': None,
            'tags': []
        }

    # For very short notes, don't bother with AI
    if len(text) < 20:
        return {
            'suggested_title': text[:50].strip(),
            'tags': []
        }

    try:
        # Truncate for API
        truncated = text[:2000] if len(text) > 2000 else text

        # Enhance prompt with user preferences
        prompt = enhance_prompt_with_preferences(TITLE_SUGGESTION_PROMPT.format(text=truncated))

        result = chat_json([
            {"role": "system", "content": "You are a note organizer. Suggest a brief title and relevant tags. Respond only with valid JSON."},
            {"role": "user", "content": prompt}
        ])

        return {
            'suggested_title': result.get('suggested_title'),
            'tags': result.get('tags', [])[:5]  # Limit to 5 tags
        }

    except Exception as e:
        print(f"General processing error: {e}")
        # Fallback: use first line as title
        first_line = text.split('\n')[0][:50].strip()
        return {
            'suggested_title': first_line if first_line else None,
            'tags': [],
            'error': str(e)
        }
