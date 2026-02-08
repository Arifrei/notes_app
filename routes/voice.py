from flask import Blueprint, request, jsonify
from services.ai.openai_client import transcribe
from services.note_service import NoteService
import tempfile
import os

voice_bp = Blueprint('voice', __name__)


@voice_bp.route('/transcribe', methods=['POST'])
def transcribe_audio():
    """
    Transcribe audio and optionally create a note.

    Expects multipart form data with:
    - audio: Audio file (webm, mp3, wav, etc.)
    - create_note: 'true' to create a meeting note from transcript
    - note_type: Optional type override (defaults to 'meeting')
    """
    if 'audio' not in request.files:
        return jsonify({'error': 'No audio file provided'}), 400

    audio_file = request.files['audio']

    if audio_file.filename == '':
        return jsonify({'error': 'Empty audio file'}), 400

    try:
        # Save to temp file (Whisper API needs a file)
        suffix = os.path.splitext(audio_file.filename)[1] or '.webm'
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            audio_file.save(tmp.name)
            tmp_path = tmp.name

        # Transcribe
        with open(tmp_path, 'rb') as f:
            transcript = transcribe(f)

        # Clean up temp file
        os.unlink(tmp_path)

        # Create note if requested
        note = None
        if request.form.get('create_note') == 'true':
            note_type = request.form.get('note_type', 'meeting')

            result = NoteService.create_note(
                content=transcript,
                note_type=note_type,
                is_transcript=True
            )
            note = result.get('note')

        return jsonify({
            'transcript': transcript,
            'note': note
        })

    except Exception as e:
        # Clean up temp file on error
        if 'tmp_path' in locals():
            try:
                os.unlink(tmp_path)
            except:
                pass

        return jsonify({'error': f'Transcription failed: {str(e)}'}), 500
