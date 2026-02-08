"""
Note Type Classifier
Classifies notes into: software_eval, meeting, general
"""
from typing import Dict, Any
from .openai_client import chat_json
from .preferences import enhance_prompt_with_preferences

CLASSIFIER_PROMPT = """Analyze this note and classify it into ONE of these types:

1. software_eval - Evaluation, review, or first impressions of software/apps/tools/platforms
   Signals: mentions app/software names, discusses features, UI/UX, limitations, pricing, comparisons

2. meeting - Notes from a meeting, call, discussion, or conversation
   Signals: mentions attendees/people, decisions made, action items, follow-ups, transcript-like content

3. general - Any other type of note (default if unclear)

Note content:
\"\"\"
{text}
\"\"\"

Respond with JSON only:
{{
    "type": "software_eval" | "meeting" | "general",
    "confidence": 0.0-1.0,
    "reasoning": "Brief explanation (1 sentence)"
}}"""


def classify_note(text: str) -> Dict[str, Any]:
    """
    Classify a note's type based on its content.

    Args:
        text: The note content to classify

    Returns:
        {
            'type': 'software_eval' | 'meeting' | 'general',
            'confidence': float (0.0-1.0),
            'reasoning': str
        }
    """
    if not text or not text.strip():
        return {
            'type': 'general',
            'confidence': 1.0,
            'reasoning': 'Empty or minimal content'
        }

    # Truncate very long texts
    truncated = text[:4000] if len(text) > 4000 else text

    try:
        # Enhance prompt with user preferences
        prompt = enhance_prompt_with_preferences(CLASSIFIER_PROMPT.format(text=truncated))

        result = chat_json([
            {"role": "system", "content": "You are a note classifier. Respond only with valid JSON."},
            {"role": "user", "content": prompt}
        ])

        # Validate response
        note_type = result.get('type', 'general')
        if note_type not in ('software_eval', 'meeting', 'general'):
            note_type = 'general'

        confidence = float(result.get('confidence', 0.5))
        confidence = max(0.0, min(1.0, confidence))

        return {
            'type': note_type,
            'confidence': confidence,
            'reasoning': result.get('reasoning', '')
        }

    except Exception as e:
        print(f"Classification error: {e}")
        return {
            'type': 'general',
            'confidence': 0.5,
            'reasoning': f'Classification failed: {str(e)}'
        }


def should_prompt_user(confidence: float) -> bool:
    """
    Determine if we should ask user to confirm the classification.

    Args:
        confidence: Classification confidence score

    Returns:
        True if confidence is low enough to warrant user confirmation
    """
    return confidence < 0.85
