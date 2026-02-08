"""
AI Chat Service
Handles chat interactions for note creation, search, and updates.
"""
import json
import re
from typing import Dict, Any, Optional, List
from .openai_client import chat, chat_json
from services.search_service import SearchService
from services.note_service import NoteService
from models.note import Note

INTENT_CLASSIFICATION_PROMPT = """Classify the user's intent from this message.

User message: "{message}"

Possible intents:
1. create_note - User wants to create a new note
2. search - User wants to find/search for notes
3. update_note - User wants to update an existing note
4. help - User needs help or guidance
5. general_chat - General conversation or unclear intent

For create_note, also identify:
- note_type: software_eval, meeting, or general
- content: The note content to save

For search, identify:
- query: What to search for

Respond with JSON:
{{
    "intent": "create_note|search|update_note|help|general_chat",
    "note_type": "software_eval|meeting|general|null",
    "content": "extracted content or null",
    "query": "search query or null",
    "confidence": 0.0-1.0
}}"""


class ChatService:
    """Service for AI chat interactions."""

    @staticmethod
    def process_message(
        message: str,
        context: Optional[Dict] = None
    ) -> Dict[str, Any]:
        """
        Process a chat message and generate response.

        Args:
            message: User's message
            context: Optional context (e.g., current note ID)

        Returns:
            {
                'response': str,
                'action': str | None,
                'data': dict | None
            }
        """
        if not message or not message.strip():
            return {
                'response': "I didn't catch that. How can I help you?",
                'action': None,
                'data': None
            }

        context = context or {}
        pending = context.get('pending_duplicate')
        if pending and isinstance(pending, dict):
            resolved = ChatService._handle_pending_duplicate_resolution(message, pending)
            if resolved:
                return resolved

        # Classify intent
        intent_data = ChatService._classify_intent(message)
        intent = intent_data.get('intent', 'general_chat')

        # Route to appropriate handler
        if intent == 'create_note':
            return ChatService._handle_create(message, intent_data)
        elif intent == 'search':
            return ChatService._handle_search(message, intent_data)
        elif intent == 'update_note':
            return ChatService._handle_update(message, intent_data, context)
        elif intent == 'help':
            return ChatService._handle_help()
        else:
            return ChatService._handle_general(message, context)

    @staticmethod
    def _classify_intent(message: str) -> Dict[str, Any]:
        """Classify user intent using AI."""
        try:
            # First try pattern matching for common commands
            lower = message.lower().strip()

            # Create patterns
            if any(lower.startswith(p) for p in [
                'add software note:', 'software note:',
                'add meeting note:', 'meeting note:',
                'add note:', 'quick note:', 'note:'
            ]):
                # Parse type and content
                if 'software' in lower[:30]:
                    note_type = 'software_eval'
                    content = message.split(':', 1)[1].strip() if ':' in message else ''
                elif 'meeting' in lower[:30]:
                    note_type = 'meeting'
                    content = message.split(':', 1)[1].strip() if ':' in message else ''
                else:
                    note_type = 'general'
                    content = message.split(':', 1)[1].strip() if ':' in message else ''

                return {
                    'intent': 'create_note',
                    'note_type': note_type,
                    'content': content,
                    'confidence': 1.0
                }

            # "create new note for/about X" (without colon)
            create_match = re.match(
                r'^\s*(?:please\s+)?(?:create|add|make)\s+(?:a\s+)?(?:new\s+)?(?:(software|meeting|general)\s+)?note(?:\s+(?:for|about|on))?\s+(.+?)\s*$',
                message,
                flags=re.IGNORECASE
            )
            if create_match:
                note_type = (create_match.group(1) or 'general').lower()
                if note_type not in ('software', 'meeting', 'general'):
                    note_type = 'general'
                note_type = 'software_eval' if note_type == 'software' else note_type
                content = create_match.group(2).strip()
                return {
                    'intent': 'create_note',
                    'note_type': note_type,
                    'content': content,
                    'confidence': 0.98
                }

            # Search patterns
            if any(lower.startswith(p) for p in [
                'do i have', 'find', 'search', 'look for', 'any notes about'
            ]):
                # Extract query
                query = lower
                for prefix in ['do i have notes about', 'do i have notes on',
                              'do i have', 'find notes about', 'find',
                              'search for', 'search', 'look for', 'any notes about']:
                    if query.startswith(prefix):
                        query = message[len(prefix):].strip()
                        break
                query = query.rstrip('?').strip()

                return {
                    'intent': 'search',
                    'query': query,
                    'confidence': 1.0
                }

            # Help patterns
            if any(lower.startswith(p) for p in ['help', 'how do i', 'what can you']):
                return {'intent': 'help', 'confidence': 1.0}

            # Fall back to AI classification
            result = chat_json([
                {"role": "system", "content": "Classify user intent. Respond only with valid JSON."},
                {"role": "user", "content": INTENT_CLASSIFICATION_PROMPT.format(message=message)}
            ])
            return result

        except Exception as e:
            print(f"Intent classification error: {e}")
            return {'intent': 'general_chat', 'confidence': 0.5}

    @staticmethod
    def _handle_create(message: str, intent_data: Dict) -> Dict[str, Any]:
        """Handle note creation intent."""
        content = intent_data.get('content', '').strip()
        note_type = intent_data.get('note_type', 'general')
        content = ChatService._normalize_create_content(content)

        # Guard against short confirmation words being treated as note content.
        generic_content = {
            'new', 'new note', 'note', 'a note', 'create new', 'create a new note'
        }
        if content.lower() in generic_content:
            content = ''

        if not content:
            return {
                'response': "What would you like to add to the note?",
                'action': 'await_content',
                'data': {'note_type': note_type}
            }

        try:
            result = NoteService.create_note(content, note_type=note_type)

            if result['status'] == 'duplicate_detected':
                duplicates = result['duplicates']
                high = duplicates.get('high', [])
                if high:
                    note = high[0]['note']
                    return {
                        'response': f"I found a similar note: **{note.get('user_title') or note.get('suggested_title') or 'Untitled'}** (similarity: {high[0]['score']:.0%}). Would you like to open it or create a new note anyway?",
                        'action': 'duplicate_detected',
                        'data': {
                            'duplicates': duplicates,
                            'pending_content': content,
                            'pending_type': note_type
                        }
                    }

            note = result['note']
            type_label = 'software evaluation' if note_type == 'software_eval' else note_type
            title = note.get('user_title') or note.get('suggested_title') or 'Untitled'

            return {
                'response': f"Created a new {type_label} note: **{title}**",
                'action': 'note_created',
                'data': {'note': note}
            }

        except Exception as e:
            return {
                'response': f"Sorry, I couldn't create the note: {str(e)}",
                'action': 'error',
                'data': {'error': str(e)}
            }

    @staticmethod
    def _normalize_create_content(content: str) -> str:
        """Strip generic wrappers the intent model may prepend."""
        if not content:
            return content
        cleaned = content.strip()
        cleaned = re.sub(
            r'^\s*(?:user\s+feedback|feedback|notes?)\s+(?:on|about)\s+',
            '',
            cleaned,
            flags=re.IGNORECASE
        )
        return cleaned.strip()

    @staticmethod
    def _handle_pending_duplicate_resolution(message: str, pending: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Resolve explicit follow-up to duplicate warning (open existing vs create new anyway)."""
        lower = message.lower().strip()

        create_signals = (
            'create new', 'new one', 'new note', 'create anyway',
            'create a new', 'make a new', 'yes create', 'create it'
        )
        open_signals = (
            'open', 'open existing', 'existing', 'show existing', 'use existing',
            'open it', 'show it'
        )

        wants_create = any(s in lower for s in create_signals)
        wants_open = any(s in lower for s in open_signals)

        if wants_create:
            pending_content = str(pending.get('pending_content') or '').strip()
            pending_type = str(pending.get('pending_type') or 'general')
            if pending_type not in ('software_eval', 'meeting', 'general'):
                pending_type = 'general'

            if not pending_content:
                return {
                    'response': "I lost the pending note content. Please paste the note text again.",
                    'action': 'await_content',
                    'data': {'note_type': pending_type, 'clear_pending_duplicate': True}
                }

            try:
                result = NoteService.create_note(
                    pending_content,
                    note_type=pending_type,
                    force_create=True
                )
                note = result.get('note')
                title = note.get('user_title') or note.get('suggested_title') or 'Untitled'
                return {
                    'response': f"Created a new note anyway: **{title}**",
                    'action': 'note_created',
                    'data': {'note': note, 'clear_pending_duplicate': True}
                }
            except Exception as e:
                return {
                    'response': f"Sorry, I couldn't create the new note: {str(e)}",
                    'action': 'error',
                    'data': {'error': str(e), 'clear_pending_duplicate': True}
                }

        if wants_open and not wants_create:
            duplicates = pending.get('duplicates') or {}
            pool = duplicates.get('high') or duplicates.get('medium') or []
            if not pool:
                return {
                    'response': "I couldn't find the original duplicate suggestion anymore. Please search by name.",
                    'action': None,
                    'data': {'clear_pending_duplicate': True}
                }

            top = pool[0]
            note = top.get('note') if isinstance(top, dict) else None
            if not note:
                return {
                    'response': "I couldn't open the suggested note. Please search for it by name.",
                    'action': None,
                    'data': {'clear_pending_duplicate': True}
                }

            title = note.get('user_title') or note.get('suggested_title') or 'Untitled'
            return {
                'response': f"Opening the existing note: **{title}**",
                'action': 'open_note',
                'data': {'note': note, 'clear_pending_duplicate': True}
            }

        return None

    @staticmethod
    def _handle_search(message: str, intent_data: Dict) -> Dict[str, Any]:
        """Handle search intent."""
        query = intent_data.get('query', '').strip()

        if not query:
            return {
                'response': "What would you like to search for?",
                'action': 'await_query',
                'data': None
            }

        try:
            results = SearchService.search(query, limit=5)

            if not results:
                return {
                    'response': f"I couldn't find any notes about \"{query}\". Would you like to create one?",
                    'action': 'no_results',
                    'data': {'query': query}
                }

            if len(results) == 1:
                note = results[0]
                title = note.get('user_title') or note.get('suggested_title') or 'Untitled'
                return {
                    'response': f"Found one note: **{title}**",
                    'action': 'search_results',
                    'data': {'results': results, 'query': query}
                }

            titles = [n.get('user_title') or n.get('suggested_title') or 'Untitled' for n in results[:3]]
            response = f"Found {len(results)} note{'s' if len(results) > 1 else ''}:\n"
            for i, title in enumerate(titles, 1):
                response += f"\n{i}. **{title}**"
            if len(results) > 3:
                response += f"\n\n...and {len(results) - 3} more."

            return {
                'response': response,
                'action': 'search_results',
                'data': {'results': results, 'query': query}
            }

        except Exception as e:
            return {
                'response': f"Search failed: {str(e)}",
                'action': 'error',
                'data': {'error': str(e)}
            }

    @staticmethod
    def _handle_update(message: str, intent_data: Dict, context: Optional[Dict]) -> Dict[str, Any]:
        """Handle note update intent."""
        # Need context to know which note to update
        if not context or not context.get('note_id'):
            return {
                'response': "Which note would you like to update? Please select a note first.",
                'action': 'need_context',
                'data': None
            }

        return {
            'response': "Note updates via chat are coming soon. For now, please edit the note directly.",
            'action': None,
            'data': None
        }

    @staticmethod
    def _handle_help() -> Dict[str, Any]:
        """Handle help request."""
        response = """Here's what I can help you with:

**Create notes:**
- "Add software note: [your impressions]"
- "Meeting note: [meeting notes]"
- "Quick note: [anything]"

**Search:**
- "Do I have notes about [topic]?"
- "Find [search term]"
- "Search [query]"

**Tips:**
- I'll automatically detect the note type if you don't specify
- For software notes, I'll organize your impressions into sections
- For meetings, I'll extract decisions and action items"""

        return {
            'response': response,
            'action': 'help',
            'data': None
        }

    @staticmethod
    def _handle_general(message: str, context: Optional[Dict]) -> Dict[str, Any]:
        """Handle general chat or unclear intent."""
        try:
            # Use AI to generate a helpful response
            system_prompt = """You are a helpful assistant for a personal notes app.
You help users organize their notes about software evaluations, meetings, and general topics.
Keep responses concise and helpful. If the user seems to want to create or search notes,
guide them on how to do so."""

            response = chat([
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": message}
            ], temperature=0.7, max_tokens=300)

            return {
                'response': response,
                'action': None,
                'data': None
            }

        except Exception as e:
            return {
                'response': "I'm not sure what you mean. Try 'help' to see what I can do.",
                'action': None,
                'data': None
            }
