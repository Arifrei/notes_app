"""
Note Service
Orchestrates note creation, AI processing, and updates.
"""
import json
from typing import Dict, Any, Optional, List
from flask import current_app
from models.note import Note
from services.ai.classifier import classify_note
from services.ai.software_processor import process_software_note, generate_display_text
from services.ai.meeting_processor import process_meeting_note, generate_meeting_display_text
from services.ai.general_processor import process_general_note
from services.embedding_service import EmbeddingService
from services.ai.openai_client import embed


class NoteService:
    """Service for note operations with AI processing."""

    @staticmethod
    def create_note(
        content: str,
        note_type: Optional[str] = None,
        title: Optional[str] = None,
        skip_ai: bool = False,
        is_transcript: bool = False,
        force_create: bool = False
    ) -> Dict[str, Any]:
        """
        Create a note with full AI processing pipeline.

        Args:
            content: Raw note content
            note_type: Optional explicit type (skips classification)
            title: Optional explicit title
            skip_ai: Skip AI processing entirely
            is_transcript: Whether content is from voice transcription

        Returns:
            {
                'note': dict,
                'classification': dict | None,
                'duplicates': dict | None,
                'status': 'created' | 'duplicate_detected'
            }
        """
        # Step 1: Check for duplicates (if AI enabled)
        duplicates = None
        if not skip_ai and not force_create and content.strip():
            duplicates = NoteService._check_duplicates(content)
            if duplicates and duplicates.get('high'):
                return {
                    'status': 'duplicate_detected',
                    'duplicates': duplicates,
                    'note': None,
                    'classification': None
                }

        # Step 2: Classify note type (if not provided)
        classification = None
        if note_type:
            final_type = note_type
        elif skip_ai or not content.strip():
            final_type = 'general'
        else:
            classification = classify_note(content)
            final_type = classification['type']

        # Step 3: Create the note
        note_id = Note.create(
            raw_text=content,
            note_type=final_type,
            user_title=title,
            display_text=content  # Initial display_text = raw
        )

        # Step 4: Type-specific AI processing
        processing_extra = {}
        if not skip_ai and content.strip():
            processing_extra = NoteService._process_by_type(note_id, content, final_type, is_transcript)

        # Step 5: Generate embeddings
        if not skip_ai and content.strip():
            NoteService._generate_embeddings(note_id)

        # Step 6: Store classification as AI metadata
        if classification:
            Note.set_ai_metadata(
                note_id,
                suggested_type=classification['type'],
                type_confidence=classification['confidence']
            )

        note = Note.get_by_id(note_id)
        return {
            'status': 'created',
            'note': note,
            'classification': classification,
            'duplicates': duplicates
        }

    @staticmethod
    def _check_duplicates(content: str) -> Optional[Dict]:
        """Check for duplicate notes using embeddings."""
        try:
            # Generate embedding for new content
            embedding = embed(content)

            # Find similar notes
            high_threshold = current_app.config.get('DUPLICATE_HIGH_THRESHOLD', 0.85)
            medium_threshold = current_app.config.get('DUPLICATE_MEDIUM_THRESHOLD', 0.75)

            result = EmbeddingService.find_duplicates(
                embedding,
                high_threshold=high_threshold,
                medium_threshold=medium_threshold
            )

            if result['high'] or result['medium']:
                # Get note details for duplicates
                high_notes = [
                    {'note': Note.get_by_id(nid), 'score': score}
                    for nid, score in result['high']
                ]
                medium_notes = [
                    {'note': Note.get_by_id(nid), 'score': score}
                    for nid, score in result['medium']
                ]
                return {
                    'high': high_notes,
                    'medium': medium_notes,
                    'highest_score': result['highest_score']
                }

            return None

        except Exception as e:
            print(f"Duplicate check error: {e}")
            return None

    @staticmethod
    def _process_by_type(note_id: int, content: str, note_type: str, is_transcript: bool = False) -> Dict[str, Any]:
        """Run type-specific AI processing. Returns extra data for frontend."""
        extra_data = {}
        try:
            if note_type == 'software_eval':
                result = process_software_note(content)
                print(f"[DEBUG] Software note result: sections={len(result.get('sections', []))}, title={result.get('suggested_title')}, error={result.get('error')}")

                # Persist per-line label decisions for audit and future UI
                if result.get('line_classification') is not None:
                    Note.set_line_classification(note_id, result.get('line_classification', []))

                # Set sections (now with nested subsections)
                if result.get('sections'):
                    Note.set_sections(note_id, result['sections'])

                    # Update display_text with formatted sections
                    display = generate_display_text(result['sections'])
                    if display:
                        Note.update(note_id, display_text=display)

                # Set AI metadata
                Note.set_ai_metadata(
                    note_id,
                    suggested_title=result.get('suggested_title'),
                    categories=result.get('categories')
                )

            elif note_type == 'meeting':
                result = process_meeting_note(content, is_transcript=is_transcript)

                # Store meeting metadata (transcript is immutable)
                Note.set_meeting_metadata(
                    note_id,
                    transcript=content if is_transcript else None,
                    summary=result.get('summary'),
                    decisions=result.get('decisions'),
                    action_items=result.get('action_items'),
                    follow_ups=result.get('follow_ups'),
                    attendees=result.get('attendees')
                )

                # Update display_text with formatted content
                display = generate_meeting_display_text(result)
                if display:
                    Note.update(note_id, display_text=display)

                # Set AI metadata
                Note.set_ai_metadata(
                    note_id,
                    suggested_title=result.get('suggested_title'),
                    summary=result.get('summary')
                )

            else:  # general
                result = process_general_note(content)

                # Only set suggested title, don't modify content
                Note.set_ai_metadata(
                    note_id,
                    suggested_title=result.get('suggested_title')
                )

        except Exception as e:
            print(f"Processing error for note {note_id}: {e}")

        return extra_data

    @staticmethod
    def _generate_embeddings(note_id: int):
        """Generate and store embeddings for a note."""
        try:
            note = Note.get_by_id(note_id)
            if not note:
                return

            # Raw text embedding
            if note.get('raw_text'):
                raw_embedding = embed(note['raw_text'])
                EmbeddingService.store(note_id, 'raw', raw_embedding, note['raw_text'])

            # Display text embedding (if different from raw)
            if note.get('display_text') and note['display_text'] != note.get('raw_text'):
                display_embedding = embed(note['display_text'])
                EmbeddingService.store(note_id, 'display', display_embedding, note['display_text'])

            # Title embedding
            title = note.get('user_title') or note.get('suggested_title')
            if title:
                title_embedding = embed(title)
                EmbeddingService.store(note_id, 'title', title_embedding, title)

            # Section embeddings for software_eval (nested structure)
            if note['type'] == 'software_eval' and note.get('sections'):
                for section in note['sections']:
                    section_type = section.get('type', 'unknown')
                    # Combine all subsection content for the section embedding
                    subsections = section.get('subsections', [])
                    if subsections:
                        combined_content = '\n'.join(
                            sub.get('content', '') for sub in subsections if sub.get('content')
                        )
                        if combined_content:
                            section_embedding = embed(combined_content)
                            EmbeddingService.store(
                                note_id,
                                f"section_{section_type}",
                                section_embedding,
                                combined_content
                            )

        except Exception as e:
            print(f"Embedding generation error for note {note_id}: {e}")

    @staticmethod
    def update_note(
        note_id: int,
        title: Optional[str] = None,
        content: Optional[str] = None,
        note_type: Optional[str] = None,
        regenerate_embeddings: bool = True
    ) -> Dict[str, Any]:
        """
        Update a note with optional re-processing.

        Args:
            note_id: Note ID to update
            title: New title (or None to keep current)
            content: New display_text content
            note_type: New type (or None to keep current)
            regenerate_embeddings: Whether to regenerate embeddings

        Returns:
            Updated note dict
        """
        existing_note = Note.get_by_id(note_id)
        if not existing_note:
            raise ValueError(f"Note {note_id} not found")

        updates = {}
        classification = None
        resolved_type = note_type if note_type is not None else existing_note.get('type', 'general')
        raw_text_stripped = (existing_note.get('raw_text') or '').strip()
        new_content_stripped = (content or '').strip() if content is not None else ''
        is_placeholder_raw = raw_text_stripped in ('', '# New Note')
        has_meaningful_content = bool(new_content_stripped and new_content_stripped != '# New Note')
        is_initial_content_save = content is not None and has_meaningful_content and is_placeholder_raw

        if title is not None:
            updates['user_title'] = title
        if content is not None:
            updates['display_text'] = content
        if note_type is not None:
            updates['type'] = note_type

        if is_initial_content_save:
            # For blank starter notes, the first meaningful edit becomes canonical raw_text.
            updates['raw_text'] = content
            updates['_user_edit_flag'] = True

            # If user did not pick a type, classify and process from first real content.
            if note_type is None and resolved_type == 'general' and current_app.config.get('OPENAI_API_KEY'):
                classification = classify_note(content)
                resolved_type = classification.get('type', 'general')
                updates['type'] = resolved_type

        if updates:
            Note.update(note_id, **updates)

        if existing_note.get('type') == 'software_eval' and resolved_type != 'software_eval':
            Note.clear_sections(note_id)
            Note.clear_line_classification(note_id)
        elif resolved_type == 'software_eval' and content is not None and not is_initial_content_save:
            # User-edited software content becomes canonical until explicit reprocess.
            Note.clear_sections(note_id)
            Note.clear_line_classification(note_id)

        if is_initial_content_save and current_app.config.get('OPENAI_API_KEY'):
            NoteService._process_by_type(note_id, content, resolved_type)
            if classification:
                Note.set_ai_metadata(
                    note_id,
                    suggested_type=classification.get('type'),
                    type_confidence=classification.get('confidence')
                )

        if regenerate_embeddings:
            NoteService._generate_embeddings(note_id)

        return Note.get_by_id(note_id)

    @staticmethod
    def reprocess_note(note_id: int) -> Dict[str, Any]:
        """
        Re-run AI processing on an existing note.
        Uses raw_text as source.
        """
        note = Note.get_by_id(note_id)
        if not note:
            raise ValueError(f"Note {note_id} not found")

        note_type = note.get('type', 'general')
        content = note.get('raw_text', '')
        if note_type == 'software_eval':
            # If user edited display content and cleared sections, reprocess from display text.
            has_sections = bool(note.get('sections'))
            display_text = (note.get('display_text') or '').strip()
            if not has_sections and display_text:
                content = display_text

        NoteService._process_by_type(note_id, content, note_type)
        NoteService._generate_embeddings(note_id)

        return Note.get_by_id(note_id)

    @staticmethod
    def accept_suggested_title(note_id: int) -> Dict[str, Any]:
        """Accept the AI-suggested title as the user title."""
        note = Note.get_by_id(note_id)
        if not note:
            raise ValueError(f"Note {note_id} not found")

        suggested = note.get('suggested_title')
        if not suggested:
            raise ValueError("No suggested title to accept")

        Note.update(note_id, user_title=suggested)
        return Note.get_by_id(note_id)
