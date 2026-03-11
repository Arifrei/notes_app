"""
AI Chat Service
Handles chat interactions for note creation, search, updates, and conversation memory.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from flask import current_app

from models.note import Note
from services.note_service import NoteService
from services.search_service import SearchService
from .chat_memory_service import ChatMemoryService
from .openai_client import chat, chat_json

INTENT_CLASSIFICATION_PROMPT = """You are the intent classifier for a software evaluation notes app.
The user dumps raw impressions and you help organize them into structured notes.

Recent conversation:
{history}

Active note context:
{note_context}

Current message: "{message}"

Classify the user's intent into ONE of these categories:

1. create_note — User provides content that should become a note. This is the DEFAULT for natural input.
   When someone describes a tool, app, or software experience, this is ALWAYS create_note with type software_eval.
   Examples: "I tried Notion today, the UI is clean but pricing is wild", "Figma's collaboration features are amazing"
2. convert_note — User wants to change an existing note's type (e.g. "convert that to a software note", "make this a meeting note")
3. answer_question — User asks a question about their notes or past evaluations.
   Examples: "what did I think about Notion's pricing?", "which tools had good APIs?", "how did I rate Figma?"
4. update_note — User wants to modify the content of the active note.
   Examples: "also add that the mobile app is slow", "remove the part about pricing", "change the rating to 4/5"
5. search — User explicitly wants to find/list notes.
   Examples: "find my notes about Notion", "search for meeting notes", "do I have notes about APIs?"
6. help — User asks for help using the app.
7. general_chat — ONLY for greetings, meta-discussion about the app, or truly off-topic chat.
   Examples: "hello", "thanks", "what is this app?"

IMPORTANT: When in doubt, classify as create_note with note_type software_eval. This app is for software evaluations — natural input about tools/software should become notes, not general chat.

Respond with JSON:
{{
    "intent": "create_note|convert_note|answer_question|update_note|search|help|general_chat",
    "note_type": "software_eval|meeting|general|null",
    "content": "extracted content or null",
    "query": "search query or null",
    "update_instruction": "requested note change or null",
    "target_type": "software_eval|meeting|general|null",
    "confidence": 0.0-1.0
}}"""


class ChatService:
    """Service for AI chat interactions."""

    @staticmethod
    def process_message(message: str, context: Optional[Dict] = None) -> Dict[str, Any]:
        """
        Process a chat message and generate response.

        Args:
            message: User's message
            context: Optional context (e.g., note_id, conversation_id)
        """
        if not message or not message.strip():
            return {
                "response": "I didn't catch that. How can I help you?",
                "action": None,
                "data": None,
            }

        context = context or {}
        session_id, memory_state = ChatMemoryService.get_or_create_session(context.get("conversation_id"))
        merged_context = ChatService._merge_context(context, memory_state)

        pending = merged_context.get("pending_duplicate")
        if pending and isinstance(pending, dict):
            resolved = ChatService._handle_pending_duplicate_resolution(message, pending)
            if resolved:
                return ChatService._finalize_response(
                    session_id, message, resolved, merged_context, memory_state, "duplicate_resolution"
                )

        awaiting = merged_context.get("awaiting")
        if awaiting and isinstance(awaiting, dict):
            follow_up = ChatService._handle_awaiting_follow_up(message, awaiting)
            if follow_up:
                return ChatService._finalize_response(
                    session_id, message, follow_up, merged_context, memory_state, "awaiting_follow_up"
                )

        intent_data = ChatService._classify_intent(message, context=merged_context)
        intent = intent_data.get("intent", "general_chat")

        # If a note is selected/remembered and user gives short feedback, treat it as note updates.
        if intent == "general_chat" and merged_context.get("note_id"):
            if ChatService._looks_like_feedback_update(message):
                intent = "update_note"
                intent_data["update_instruction"] = message.strip()

        if intent == "create_note":
            clarification = ChatService._maybe_request_create_type_clarification(intent_data)
            if clarification:
                return ChatService._finalize_response(
                    session_id, message, clarification, merged_context, memory_state, "clarify_create_type"
                )

        if intent == "create_note":
            result = ChatService._handle_create(message, intent_data)
        elif intent == "convert_note":
            result = ChatService._handle_convert(intent_data, merged_context)
        elif intent == "answer_question":
            result = ChatService._handle_answer_question(message, intent_data, merged_context)
        elif intent == "search":
            result = ChatService._handle_search(message, intent_data)
        elif intent == "update_note":
            result = ChatService._handle_update(message, intent_data, merged_context)
        elif intent == "help":
            result = ChatService._handle_help()
        else:
            memory_messages = ChatMemoryService.get_recent_messages(session_id, limit=8)
            result = ChatService._handle_general(message, merged_context, memory_messages)

        return ChatService._finalize_response(session_id, message, result, merged_context, memory_state, intent)

    @staticmethod
    def _finalize_response(
        session_id: str,
        user_message: str,
        result: Dict[str, Any],
        merged_context: Dict[str, Any],
        previous_state: Dict[str, Any],
        intent: str,
    ) -> Dict[str, Any]:
        """Attach metadata and persist conversation state."""
        final = dict(result or {})
        final["conversation_id"] = session_id

        next_state = ChatService._build_next_state(previous_state, merged_context, final, intent)
        ChatMemoryService.save_state(session_id, next_state)
        ChatMemoryService.record_turn(session_id, user_message, final.get("response", ""))
        return final

    @staticmethod
    def _merge_context(context: Dict[str, Any], memory_state: Dict[str, Any]) -> Dict[str, Any]:
        """Merge request context with persisted session state."""
        merged: Dict[str, Any] = {}

        if context.get("note_id") is not None:
            merged["note_id"] = context.get("note_id")
        elif memory_state.get("active_note_id") is not None:
            merged["note_id"] = memory_state.get("active_note_id")

        pending = context.get("pending_duplicate")
        if pending is None:
            pending = memory_state.get("pending_duplicate")
        if pending:
            merged["pending_duplicate"] = pending

        awaiting = context.get("awaiting")
        if awaiting is None:
            awaiting = memory_state.get("awaiting")
        if awaiting:
            merged["awaiting"] = awaiting

        if isinstance(context.get("history"), list):
            merged["history"] = context.get("history")

        if context.get("conversation_id"):
            merged["conversation_id"] = context.get("conversation_id")

        return merged

    @staticmethod
    def _build_next_state(
        previous_state: Dict[str, Any],
        merged_context: Dict[str, Any],
        result: Dict[str, Any],
        intent: str,
    ) -> Dict[str, Any]:
        """Persist only the state needed for natural follow-up conversation."""
        state: Dict[str, Any] = {
            "active_note_id": previous_state.get("active_note_id"),
            "pending_duplicate": previous_state.get("pending_duplicate"),
            "awaiting": previous_state.get("awaiting"),
            "last_intent": intent,
        }

        if merged_context.get("note_id") is not None:
            state["active_note_id"] = merged_context.get("note_id")

        action = result.get("action")
        data = result.get("data") or {}

        note = data.get("note")
        if isinstance(note, dict) and note.get("id") is not None:
            state["active_note_id"] = note.get("id")

        if action == "duplicate_detected":
            state["pending_duplicate"] = {
                "pending_content": data.get("pending_content") or "",
                "pending_type": data.get("pending_type") or "general",
                "duplicates": data.get("duplicates") or {},
            }
        elif data.get("clear_pending_duplicate"):
            state["pending_duplicate"] = None
        elif merged_context.get("pending_duplicate"):
            state["pending_duplicate"] = merged_context.get("pending_duplicate")

        if action == "await_content":
            note_type = data.get("note_type") or "general"
            state["awaiting"] = {"type": "create_content", "note_type": note_type}
        elif action == "await_query":
            state["awaiting"] = {"type": "search_query"}
        elif action == "await_type_confirmation":
            pending_content = (data.get("pending_content") or "").strip()
            if pending_content:
                state["awaiting"] = {
                    "type": "confirm_create_type",
                    "pending_content": pending_content,
                    "suggested_type": data.get("suggested_type") or "general",
                }
        elif action in {"note_created", "note_updated", "note_converted", "search_results", "answer_result", "cancelled", "need_context"}:
            state["awaiting"] = None
        elif merged_context.get("awaiting"):
            state["awaiting"] = merged_context.get("awaiting")

        return state

    @staticmethod
    def _classify_intent(message: str, context: Optional[Dict] = None) -> Dict[str, Any]:
        """Classify user intent using pattern matching with AI fallback."""
        try:
            lower = message.lower().strip()
            context = context or {}

            # --- Fast-path regex patterns (explicit commands) ---

            if any(
                lower.startswith(p)
                for p in [
                    "add software note:",
                    "software note:",
                    "add meeting note:",
                    "meeting note:",
                    "add note:",
                    "quick note:",
                    "note:",
                ]
            ):
                if "software" in lower[:30]:
                    note_type = "software_eval"
                    content = message.split(":", 1)[1].strip() if ":" in message else ""
                elif "meeting" in lower[:30]:
                    note_type = "meeting"
                    content = message.split(":", 1)[1].strip() if ":" in message else ""
                else:
                    note_type = "general"
                    content = message.split(":", 1)[1].strip() if ":" in message else ""

                return {
                    "intent": "create_note",
                    "note_type": note_type,
                    "content": content,
                    "confidence": 1.0,
                }

            create_match = re.match(
                r"^\s*(?:please\s+)?(?:create|add|make)\s+(?:a\s+)?(?:new\s+)?(?:(software|meeting|general)\s+)?note(?:\s+(?:for|about|on))?\s+(.+?)\s*$",
                message,
                flags=re.IGNORECASE,
            )
            if create_match:
                note_type = (create_match.group(1) or "general").lower()
                if note_type not in ("software", "meeting", "general"):
                    note_type = "general"
                note_type = "software_eval" if note_type == "software" else note_type
                content = create_match.group(2).strip()
                return {
                    "intent": "create_note",
                    "note_type": note_type,
                    "content": content,
                    "confidence": 0.98,
                }

            # --- Conversion pattern matching ---
            convert_match = re.match(
                r"^\s*(?:please\s+)?(?:convert|change|switch|make)\s+(?:this|that|it|the note)?\s*(?:to|into)\s+(?:a\s+)?(?:an?\s+)?(software|software eval|software evaluation|meeting|general)\s*(?:note|type)?\s*$",
                message,
                flags=re.IGNORECASE,
            )
            if convert_match:
                raw_type = convert_match.group(1).lower()
                if "software" in raw_type:
                    target_type = "software_eval"
                elif "meeting" in raw_type:
                    target_type = "meeting"
                else:
                    target_type = "general"
                return {
                    "intent": "convert_note",
                    "target_type": target_type,
                    "confidence": 1.0,
                }

            if any(lower.startswith(p) for p in ["do i have", "find", "search", "look for", "any notes about"]):
                query = lower
                for prefix in [
                    "do i have notes about",
                    "do i have notes on",
                    "do i have",
                    "find notes about",
                    "find",
                    "search for",
                    "search",
                    "look for",
                    "any notes about",
                ]:
                    if query.startswith(prefix):
                        query = message[len(prefix) :].strip()
                        break
                query = query.rstrip("?").strip()
                return {"intent": "search", "query": query, "confidence": 1.0}

            if ChatService._looks_like_explicit_update(lower):
                return {
                    "intent": "update_note",
                    "update_instruction": message.strip(),
                    "confidence": 0.95,
                }

            if any(lower.startswith(p) for p in ["help", "how do i", "what can you"]):
                return {"intent": "help", "confidence": 1.0}

            # --- Build context for AI classification ---
            history_block = "(no prior messages)"
            history = context.get("history") or []
            if history:
                lines = []
                for item in history[-6:]:
                    role = item.get("role")
                    content_text = (item.get("content") or "").strip()
                    if role in {"user", "assistant"} and content_text:
                        lines.append(f"{role}: {content_text}")
                if lines:
                    history_block = "\n".join(lines)

            note_context = "(no active note)"
            note_id = context.get("note_id")
            if note_id:
                try:
                    note = Note.get_by_id(note_id)
                    if note:
                        title = note.get("user_title") or note.get("suggested_title") or "Untitled"
                        ntype = note.get("type", "general")
                        snippet = (note.get("display_text") or note.get("raw_text") or "")[:200]
                        note_context = f"Title: {title}\nType: {ntype}\nContent preview: {snippet}"
                except Exception:
                    pass

            prompt = INTENT_CLASSIFICATION_PROMPT.format(
                history=history_block,
                note_context=note_context,
                message=message,
            )

            result = chat_json(
                [
                    {"role": "system", "content": "Classify user intent for a software evaluation notes app. Respond only with valid JSON."},
                    {"role": "user", "content": prompt},
                ]
            )
            return result if isinstance(result, dict) else {"intent": "general_chat", "confidence": 0.5}

        except Exception as e:
            print(f"Intent classification error: {e}")
            return {"intent": "general_chat", "confidence": 0.5}

    @staticmethod
    def _looks_like_explicit_update(lower_message: str) -> bool:
        patterns = (
            "update note",
            "update this note",
            "edit note",
            "edit this note",
            "change note",
            "change this note",
            "revise note",
            "rewrite note",
            "add to note",
            "remove from note",
        )
        if any(p in lower_message for p in patterns):
            return True
        return bool(re.match(r"^\s*(append|remove|replace)\s+", lower_message))

    @staticmethod
    def _looks_like_feedback_update(message: str) -> bool:
        """Heuristic for short follow-up feedback while a note is active."""
        lower = message.strip().lower()
        if not lower:
            return False
        if lower in {"help", "search", "find", "create", "new note"}:
            return False
        # Exclude conversion phrases — these should route to convert_note, not update
        if re.match(
            r"^\s*(?:convert|switch|make)\s+(?:this|that|it)?\s*(?:to|into)\s+",
            lower,
        ):
            return False
        if lower.startswith(("also ", "add ", "remove ", "change ", "update ", "replace ", "fix ")):
            return True
        if "note" in lower and any(word in lower for word in ("update", "edit", "change", "remove", "add")):
            return True
        return False

    @staticmethod
    def _handle_awaiting_follow_up(message: str, awaiting: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Continue a multi-step flow without requiring the user to restate intent."""
        lower = message.strip().lower()
        if lower in {"cancel", "never mind", "nevermind", "stop"}:
            return {
                "response": "Okay, cancelled.",
                "action": "cancelled",
                "data": None,
            }

        if any(lower.startswith(p) for p in ("help", "search", "find", "do i have", "look for")):
            # Let normal intent routing handle explicit commands while preserving awaiting state.
            return None

        await_type = awaiting.get("type")
        if await_type == "create_content":
            note_type = awaiting.get("note_type") or "general"
            return ChatService._handle_create(
                message,
                {
                    "content": message.strip(),
                    "note_type": note_type,
                },
            )

        if await_type == "search_query":
            return ChatService._handle_search(
                message,
                {
                    "query": message.strip(),
                },
            )

        if await_type == "confirm_create_type":
            pending_content = (awaiting.get("pending_content") or "").strip()
            if not pending_content:
                return {
                    "response": "I lost the pending note text. Please paste it again.",
                    "action": "await_content",
                    "data": {"note_type": "general"},
                }

            chosen_type = ChatService._parse_note_type_reply(message)
            if not chosen_type:
                suggested = awaiting.get("suggested_type") or "general"
                return {
                    "response": (
                        "Please choose one: software evaluation, meeting, or general. "
                        f"(Current guess: {suggested.replace('_', ' ')})"
                    ),
                    "action": "await_type_confirmation",
                    "data": {
                        "pending_content": pending_content,
                        "suggested_type": suggested,
                    },
                }

            return ChatService._handle_create(
                pending_content,
                {
                    "content": pending_content,
                    "note_type": chosen_type,
                },
            )

        return None

    @staticmethod
    def _handle_create(message: str, intent_data: Dict[str, Any]) -> Dict[str, Any]:
        """Handle note creation intent."""
        content = (intent_data.get("content") or "").strip()
        note_type = intent_data.get("note_type") or "general"
        content = ChatService._normalize_create_content(content)

        generic_content = {"new", "new note", "note", "a note", "create new", "create a new note"}
        if content.lower() in generic_content:
            content = ""

        if not content:
            return {
                "response": "What would you like to add to the note?",
                "action": "await_content",
                "data": {"note_type": note_type},
            }

        try:
            result = NoteService.create_note(content, note_type=note_type)

            if result["status"] == "duplicate_detected":
                duplicates = result["duplicates"]
                high = duplicates.get("high", [])
                if high:
                    note = high[0]["note"]
                    title = note.get("user_title") or note.get("suggested_title") or "Untitled"
                    return {
                        "response": (
                            f"I found a similar note: **{title}** (similarity: {high[0]['score']:.0%}). "
                            "Would you like to open it or create a new note anyway?"
                        ),
                        "action": "duplicate_detected",
                        "data": {
                            "duplicates": duplicates,
                            "pending_content": content,
                            "pending_type": note_type,
                        },
                    }

            note = result["note"]
            type_label = "software evaluation" if note_type == "software_eval" else note_type
            title = note.get("user_title") or note.get("suggested_title") or "Untitled"

            return {
                "response": f"Created a new {type_label} note: **{title}**",
                "action": "note_created",
                "data": {"note": note},
            }

        except Exception as e:
            return {
                "response": f"Sorry, I couldn't create the note: {str(e)}",
                "action": "error",
                "data": {"error": str(e)},
            }

    @staticmethod
    def _normalize_create_content(content: str) -> str:
        """Strip generic wrappers the intent model may prepend."""
        if not content:
            return content
        cleaned = content.strip()
        cleaned = re.sub(
            r"^\s*(?:user\s+feedback|feedback|notes?)\s+(?:on|about)\s+",
            "",
            cleaned,
            flags=re.IGNORECASE,
        )
        return cleaned.strip()

    @staticmethod
    def _maybe_request_create_type_clarification(intent_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        content = ChatService._normalize_create_content((intent_data.get("content") or "").strip())
        if not content:
            return None

        try:
            confidence = float(intent_data.get("confidence", 1.0))
        except (TypeError, ValueError):
            confidence = 1.0

        threshold = float(current_app.config.get("CHAT_CREATE_CLARIFY_THRESHOLD", 0.85))
        if confidence >= threshold:
            return None

        suggested_type = intent_data.get("note_type") or "general"
        if suggested_type not in {"software_eval", "meeting", "general"}:
            suggested_type = "general"

        suggested_label = "software evaluation" if suggested_type == "software_eval" else suggested_type
        return {
            "response": (
                "Quick check before I save this: should this be a software evaluation, "
                f"a meeting note, or a general note? (Current guess: {suggested_label})"
            ),
            "action": "await_type_confirmation",
            "data": {
                "pending_content": content,
                "suggested_type": suggested_type,
                "confidence": confidence,
            },
        }

    @staticmethod
    def _parse_note_type_reply(message: str) -> Optional[str]:
        lower = (message or "").strip().lower()
        if not lower:
            return None
        if "software" in lower or "app eval" in lower or "tool eval" in lower:
            return "software_eval"
        if "meeting" in lower or "call" in lower or "discussion" in lower:
            return "meeting"
        if "general" in lower or "regular" in lower or "misc" in lower:
            return "general"
        return None

    @staticmethod
    def _handle_pending_duplicate_resolution(message: str, pending: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Resolve duplicate warning follow-up (open existing vs create new anyway)."""
        lower = message.lower().strip()

        create_signals = (
            "create new",
            "new one",
            "new note",
            "create anyway",
            "create a new",
            "make a new",
            "yes create",
            "create it",
        )
        open_signals = (
            "open",
            "open existing",
            "existing",
            "show existing",
            "use existing",
            "open it",
            "show it",
        )

        wants_create = any(s in lower for s in create_signals)
        wants_open = any(s in lower for s in open_signals)

        if wants_create:
            pending_content = str(pending.get("pending_content") or "").strip()
            pending_type = str(pending.get("pending_type") or "general")
            if pending_type not in ("software_eval", "meeting", "general"):
                pending_type = "general"

            if not pending_content:
                return {
                    "response": "I lost the pending note content. Please paste the note text again.",
                    "action": "await_content",
                    "data": {"note_type": pending_type, "clear_pending_duplicate": True},
                }

            try:
                result = NoteService.create_note(pending_content, note_type=pending_type, force_create=True)
                note = result.get("note")
                title = note.get("user_title") or note.get("suggested_title") or "Untitled"
                return {
                    "response": f"Created a new note anyway: **{title}**",
                    "action": "note_created",
                    "data": {"note": note, "clear_pending_duplicate": True},
                }
            except Exception as e:
                return {
                    "response": f"Sorry, I couldn't create the new note: {str(e)}",
                    "action": "error",
                    "data": {"error": str(e), "clear_pending_duplicate": True},
                }

        if wants_open and not wants_create:
            duplicates = pending.get("duplicates") or {}
            pool = duplicates.get("high") or duplicates.get("medium") or []
            if not pool:
                return {
                    "response": "I couldn't find the original duplicate suggestion anymore. Please search by name.",
                    "action": None,
                    "data": {"clear_pending_duplicate": True},
                }

            top = pool[0]
            note = top.get("note") if isinstance(top, dict) else None
            if not note:
                return {
                    "response": "I couldn't open the suggested note. Please search for it by name.",
                    "action": None,
                    "data": {"clear_pending_duplicate": True},
                }

            title = note.get("user_title") or note.get("suggested_title") or "Untitled"
            return {
                "response": f"Opening the existing note: **{title}**",
                "action": "open_note",
                "data": {"note": note, "clear_pending_duplicate": True},
            }

        return None

    @staticmethod
    def _handle_search(message: str, intent_data: Dict[str, Any]) -> Dict[str, Any]:
        """Handle search intent."""
        query = (intent_data.get("query") or "").strip()

        if not query:
            return {
                "response": "What would you like to search for?",
                "action": "await_query",
                "data": None,
            }

        try:
            results = SearchService.search(query, limit=5)

            if not results:
                return {
                    "response": f"I couldn't find any notes about \"{query}\". Would you like to create one?",
                    "action": "no_results",
                    "data": {"query": query},
                }

            if len(results) == 1:
                note = results[0]
                title = note.get("user_title") or note.get("suggested_title") or "Untitled"
                return {
                    "response": f"Found one note: **{title}**",
                    "action": "search_results",
                    "data": {"results": results, "query": query, "note": note},
                }

            titles = [n.get("user_title") or n.get("suggested_title") or "Untitled" for n in results[:3]]
            response = f"Found {len(results)} note{'s' if len(results) > 1 else ''}:\n"
            for i, title in enumerate(titles, 1):
                response += f"\n{i}. **{title}**"
            if len(results) > 3:
                response += f"\n\n...and {len(results) - 3} more."

            return {
                "response": response,
                "action": "search_results",
                "data": {"results": results, "query": query},
            }

        except Exception as e:
            return {
                "response": f"Search failed: {str(e)}",
                "action": "error",
                "data": {"error": str(e)},
            }

    @staticmethod
    def _handle_update(message: str, intent_data: Dict[str, Any], context: Optional[Dict]) -> Dict[str, Any]:
        """Handle note update intent using selected note or remembered conversation context."""
        context = context or {}
        note_id = context.get("note_id")
        if note_id is None:
            return {
                "response": "Which note would you like to update? Please select a note first.",
                "action": "need_context",
                "data": None,
            }

        note = Note.get_by_id(note_id)
        if not note:
            return {
                "response": "I couldn't find that note. Please pick a note and try again.",
                "action": "need_context",
                "data": None,
            }

        instruction = (intent_data.get("update_instruction") or "").strip()
        if not instruction:
            instruction = ChatService._extract_update_instruction(message)

        if not instruction:
            return {
                "response": "What change would you like me to make to this note?",
                "action": "await_content",
                "data": {"note_type": note.get("type", "general")},
            }

        try:
            current_text = note.get("display_text") or note.get("raw_text") or ""
            updated_text = ChatService._apply_update_instruction(
                current_text=current_text,
                instruction=instruction,
                note_type=note.get("type", "general"),
                history=context.get("history") or [],
            )

            updated = NoteService.update_note(note_id, content=updated_text)
            title = updated.get("user_title") or updated.get("suggested_title") or "Untitled"
            return {
                "response": f"Updated note: **{title}**",
                "action": "note_updated",
                "data": {"note": updated},
            }
        except Exception as e:
            return {
                "response": f"Sorry, I couldn't update the note: {str(e)}",
                "action": "error",
                "data": {"error": str(e)},
            }

    @staticmethod
    def _handle_convert(intent_data: Dict[str, Any], context: Optional[Dict]) -> Dict[str, Any]:
        """Handle note type conversion."""
        context = context or {}
        note_id = context.get("note_id")
        if note_id is None:
            return {
                "response": "Which note should I convert? Please select a note first.",
                "action": "need_context",
                "data": None,
            }

        note = Note.get_by_id(note_id)
        if not note:
            return {
                "response": "I couldn't find that note. Please pick a note and try again.",
                "action": "need_context",
                "data": None,
            }

        target_type = (intent_data.get("target_type") or "").strip()
        if target_type not in ("software_eval", "meeting", "general"):
            return {
                "response": "What type should I convert it to? Options: software evaluation, meeting, or general.",
                "action": None,
                "data": None,
            }

        current_type = note.get("type", "general")
        if current_type == target_type:
            label = "software evaluation" if target_type == "software_eval" else target_type
            return {
                "response": f"This note is already a {label} note.",
                "action": None,
                "data": None,
            }

        try:
            NoteService.update_note(note_id, note_type=target_type)
            updated = NoteService.reprocess_note(note_id)
            title = updated.get("user_title") or updated.get("suggested_title") or "Untitled"
            label = "software evaluation" if target_type == "software_eval" else target_type
            return {
                "response": f"Converted **{title}** to a {label} note and reprocessed it.",
                "action": "note_updated",
                "data": {"note": updated},
            }
        except Exception as e:
            return {
                "response": f"Sorry, I couldn't convert the note: {str(e)}",
                "action": "error",
                "data": {"error": str(e)},
            }

    @staticmethod
    def _handle_answer_question(message: str, intent_data: Dict[str, Any], context: Optional[Dict]) -> Dict[str, Any]:
        """Handle questions about the user's notes by searching and synthesizing an answer."""
        query = (intent_data.get("query") or "").strip()
        if not query:
            # Extract a search query from the question itself
            query = re.sub(
                r"^\s*(?:what|how|which|where|when|did|do|does|can|could|tell me)\s+",
                "",
                message.strip(),
                flags=re.IGNORECASE,
            ).rstrip("?").strip()
        if not query:
            query = message.strip()

        try:
            results = SearchService.search(query, limit=5)

            if not results:
                return {
                    "response": f"I couldn't find any notes related to that. Would you like to search for something else?",
                    "action": "no_results",
                    "data": {"query": query},
                }

            # Build context from search results for the AI
            note_snippets = []
            for i, note in enumerate(results[:5], 1):
                title = note.get("user_title") or note.get("suggested_title") or "Untitled"
                ntype = note.get("type", "general")
                content = (note.get("display_text") or note.get("raw_text") or "")[:500]
                note_snippets.append(f"[Note {i}] \"{title}\" (type: {ntype})\n{content}")

            notes_context = "\n\n".join(note_snippets)

            system_prompt = """You are a knowledge assistant for a software evaluation notes app.
Answer the user's question using ONLY information from their notes provided below.
Be specific and cite which notes you're referencing (use the note titles).
If the notes don't contain enough information to fully answer, say so.
Keep your answer concise and direct."""

            user_prompt = f"""User's notes:
{notes_context}

Question: {message}"""

            answer = chat(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.3,
                max_tokens=1000,
            )

            return {
                "response": answer,
                "action": "answer_result",
                "data": {"results": results[:5], "query": query},
            }

        except Exception as e:
            return {
                "response": f"Sorry, I couldn't search your notes: {str(e)}",
                "action": "error",
                "data": {"error": str(e)},
            }

    @staticmethod
    def _extract_update_instruction(message: str) -> str:
        """Extract the requested change text from update-style commands."""
        original = message.strip()
        if re.match(
            r"^\s*(?:please\s+)?(?:update|edit|change|revise|rewrite)\s+(?:this|that|the|current)?\s*note\s*$",
            original,
            flags=re.IGNORECASE,
        ):
            return ""

        cleaned = original
        cleaned = re.sub(
            r"^\s*(?:please\s+)?(?:update|edit|change|revise|rewrite|append|add|remove|replace)\s+(?:this|that|the|current)?\s*note(?:\s+(?:to|with|by))?\s*",
            "",
            cleaned,
            flags=re.IGNORECASE,
        )
        return cleaned.strip() or original

    @staticmethod
    def _apply_update_instruction(
        current_text: str, instruction: str, note_type: str, history: List[Dict[str, str]]
    ) -> str:
        """Apply feedback to note content using AI when available, deterministic fallback otherwise."""
        if not current_text.strip():
            return instruction.strip()

        if not current_app.config.get("OPENAI_API_KEY"):
            return ChatService._fallback_update_text(current_text, instruction)

        history_lines = []
        for item in history[-6:]:
            role = item.get("role")
            content = (item.get("content") or "").strip()
            if role in {"user", "assistant"} and content:
                history_lines.append(f"{role}: {content}")
        history_block = "\n".join(history_lines) if history_lines else "(none)"

        system_prompt = """You edit note content based on user feedback.
Return only the updated note text. Do not add explanation, headings, or code fences.
Preserve important existing details unless the user explicitly asks to remove or replace them."""

        user_prompt = f"""Note type: {note_type}
Conversation context:
{history_block}

Current note:
{current_text}

Requested update:
{instruction}

Return the full updated note text only."""

        revised = chat(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
            max_tokens=2000,
        )
        cleaned = ChatService._strip_code_fences(revised).strip()
        return cleaned or ChatService._fallback_update_text(current_text, instruction)

    @staticmethod
    def _fallback_update_text(current_text: str, instruction: str) -> str:
        """Best-effort non-AI fallback when model access is unavailable."""
        lower = instruction.lower().strip()
        replace_match = re.match(r"^(?:replace with|set to)\s+(.+)$", instruction.strip(), flags=re.IGNORECASE)
        if replace_match:
            return replace_match.group(1).strip()
        if lower.startswith("append "):
            return f"{current_text.rstrip()}\n\n{instruction[7:].strip()}"
        return f"{current_text.rstrip()}\n\nUpdate requested: {instruction.strip()}"

    @staticmethod
    def _strip_code_fences(text: str) -> str:
        """Remove accidental markdown code fences from model output."""
        cleaned = text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```[a-zA-Z0-9_-]*\n?", "", cleaned)
            cleaned = re.sub(r"\n?```$", "", cleaned)
        return cleaned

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

**Update selected note:**
- "Update this note to include [feedback]"
- "Also add [detail]"
- "Remove [line or idea]"

**Tips:**
- I remember this chat context in the current conversation
- If a note is selected, short follow-up feedback can update it directly"""

        return {"response": response, "action": "help", "data": None}

    @staticmethod
    def _handle_general(message: str, context: Optional[Dict], memory_messages: List[Dict[str, str]]) -> Dict[str, Any]:
        """Handle general chat or unclear intent using recent conversation memory."""
        try:
            system_prompt = """You are the AI assistant for a software evaluation notes app. Your primary purpose is helping users capture, organize, and retrieve notes about software tools they're evaluating.

You can:
- Create structured notes from raw impressions (software evaluations, meetings, general)
- Search and answer questions about existing notes
- Update and convert notes between types
- Have natural conversations about the user's workflow

Personality: Friendly, concise, and proactive. If the user mentions a tool or software experience in conversation, suggest saving it as a note. If they seem to be looking for something, offer to search their notes.

Keep responses helpful and concise. Use prior conversation context when relevant."""

            prompt_messages = [{"role": "system", "content": system_prompt}]
            prompt_messages.extend(ChatService._prepare_general_history(message, context, memory_messages))
            prompt_messages.append({"role": "user", "content": message})

            response = chat(prompt_messages, temperature=0.7, max_tokens=1000)
            return {"response": response, "action": None, "data": None}
        except Exception:
            return {
                "response": "I'm not sure what you mean. Try 'help' to see what I can do.",
                "action": None,
                "data": None,
            }

    @staticmethod
    def _prepare_general_history(
        current_message: str, context: Optional[Dict], memory_messages: List[Dict[str, str]]
    ) -> List[Dict[str, str]]:
        """Build safe compact history for general chat completions."""
        messages: List[Dict[str, str]] = []
        seen: set[tuple[str, str]] = set()

        for item in memory_messages[-8:]:
            role = item.get("role")
            content = (item.get("content") or "").strip()
            if role in {"user", "assistant"} and content:
                key = (role, content)
                if key not in seen:
                    messages.append({"role": role, "content": content})
                    seen.add(key)

        context_history = (context or {}).get("history") or []
        for item in context_history[-6:]:
            role = item.get("role")
            content = (item.get("content") or "").strip()
            if role in {"user", "assistant"} and content:
                if role == "user" and content == current_message.strip():
                    continue
                key = (role, content)
                if key not in seen:
                    messages.append({"role": role, "content": content})
                    seen.add(key)

        return messages[-8:]
