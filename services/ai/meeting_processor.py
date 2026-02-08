"""
Meeting Note Processor
Extracts structured information from meeting notes.
"""
from typing import Dict, Any, List
from .openai_client import chat_json
from .preferences import enhance_prompt_with_preferences

MEETING_EXTRACTION_PROMPT = """Extract structured information from this meeting note.

CRITICAL RULES:
1. ONLY use information present in the original note
2. NEVER fabricate attendees, dates, decisions, or action items
3. If something is unclear, preserve it exactly or mark as unclear
4. Do not infer or assume information not stated

Original note:
\"\"\"
{text}
\"\"\"

Extract:
- meeting_topic: Main subject/purpose of the meeting
- attendees: List of people mentioned (empty array if none)
- decisions: Key decisions made (empty array if none)
- action_items: Tasks with owners if mentioned
- follow_ups: Next steps or future items
- summary: 2-3 sentence summary of the meeting

Respond with JSON:
{{
    "meeting_topic": "Topic or null",
    "suggested_title": "Meeting: Topic",
    "attendees": ["Person 1", "Person 2"],
    "decisions": ["Decision 1", "Decision 2"],
    "action_items": [
        {{"task": "Task description", "owner": "Person or null", "due": "Date or null"}}
    ],
    "follow_ups": ["Follow-up 1"],
    "summary": "Brief summary"
}}"""


def process_meeting_note(text: str, is_transcript: bool = False) -> Dict[str, Any]:
    """
    Process a meeting note to extract structured information.

    Args:
        text: The raw note content (or transcript)
        is_transcript: Whether this is a voice transcript

    Returns:
        {
            'meeting_topic': str | None,
            'suggested_title': str | None,
            'attendees': [str, ...],
            'decisions': [str, ...],
            'action_items': [{'task': str, 'owner': str | None, 'due': str | None}, ...],
            'follow_ups': [str, ...],
            'summary': str | None
        }
    """
    if not text or not text.strip():
        return {
            'meeting_topic': None,
            'suggested_title': None,
            'attendees': [],
            'decisions': [],
            'action_items': [],
            'follow_ups': [],
            'summary': None
        }

    try:
        system_msg = "You are a meeting notes organizer. Extract and structure information WITHOUT adding anything not in the original text. Respond only with valid JSON."
        if is_transcript:
            system_msg += " This is a voice transcript, so be forgiving of transcription errors."

        # Enhance prompt with user preferences
        prompt = enhance_prompt_with_preferences(MEETING_EXTRACTION_PROMPT.format(text=text))

        result = chat_json([
            {"role": "system", "content": system_msg},
            {"role": "user", "content": prompt}
        ])

        # Validate action items structure
        action_items = []
        for item in result.get('action_items', []):
            if isinstance(item, dict) and 'task' in item:
                action_items.append({
                    'task': item['task'],
                    'owner': item.get('owner'),
                    'due': item.get('due')
                })
            elif isinstance(item, str):
                action_items.append({'task': item, 'owner': None, 'due': None})

        return {
            'meeting_topic': result.get('meeting_topic'),
            'suggested_title': result.get('suggested_title'),
            'attendees': result.get('attendees', []),
            'decisions': result.get('decisions', []),
            'action_items': action_items,
            'follow_ups': result.get('follow_ups', []),
            'summary': result.get('summary')
        }

    except Exception as e:
        print(f"Meeting processing error: {e}")
        return {
            'meeting_topic': None,
            'suggested_title': None,
            'attendees': [],
            'decisions': [],
            'action_items': [],
            'follow_ups': [],
            'summary': None,
            'error': str(e)
        }


def generate_meeting_display_text(data: Dict[str, Any], include_transcript: bool = False, transcript: str = None) -> str:
    """
    Generate formatted display text for a meeting note.

    Args:
        data: Processed meeting data
        include_transcript: Whether to include original transcript
        transcript: The original transcript text

    Returns:
        Formatted display text
    """
    parts = []

    if data.get('summary'):
        parts.append(f"## Summary\n{data['summary']}")

    if data.get('attendees'):
        parts.append(f"## Attendees\n" + '\n'.join(f"- {a}" for a in data['attendees']))

    if data.get('decisions'):
        parts.append(f"## Decisions\n" + '\n'.join(f"- {d}" for d in data['decisions']))

    if data.get('action_items'):
        items = []
        for item in data['action_items']:
            line = f"- {item['task']}"
            if item.get('owner'):
                line += f" (@{item['owner']})"
            if item.get('due'):
                line += f" [Due: {item['due']}]"
            items.append(line)
        parts.append(f"## Action Items\n" + '\n'.join(items))

    if data.get('follow_ups'):
        parts.append(f"## Follow-ups\n" + '\n'.join(f"- {f}" for f in data['follow_ups']))

    if include_transcript and transcript:
        parts.append(f"## Transcript\n{transcript}")

    return '\n\n'.join(parts)
