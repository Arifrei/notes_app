"""
AI Cleanup Service
Provides AI-powered cleanup with diff preview.
"""
from typing import Dict, Any
from .openai_client import chat
from .preferences import enhance_prompt_with_preferences
import difflib

CLEANUP_PROMPT = """Clean up this note for better readability while preserving all meaning.

CRITICAL RULES:
1. ONLY improve formatting and readability
2. NEVER add information not in the original
3. NEVER remove or change the meaning of any content
4. NEVER make the tone more positive or negative
5. Preserve the user's voice and style
6. Fix obvious typos but preserve intentional informal language
7. Add paragraph breaks and bullet points where helpful
8. Keep technical terms and proper nouns exactly as written

Note type: {note_type}

Original:
\"\"\"
{text}
\"\"\"

Return ONLY the cleaned up text, no explanations or JSON."""


def generate_cleanup_preview(text: str, note_type: str = 'general') -> Dict[str, Any]:
    """
    Generate a cleanup preview with diff.

    Args:
        text: Original note text
        note_type: Type of note for context

    Returns:
        {
            'original_text': str,
            'cleaned_text': str,
            'diff_html': str,
            'has_changes': bool
        }
    """
    if not text or not text.strip():
        return {
            'original_text': text,
            'cleaned_text': text,
            'diff_html': '',
            'has_changes': False
        }

    try:
        # Enhance prompt with user preferences
        prompt = enhance_prompt_with_preferences(CLEANUP_PROMPT.format(text=text, note_type=note_type))

        cleaned = chat([
            {"role": "system", "content": "You are an editor. Clean up text for readability without changing meaning. Return only the cleaned text."},
            {"role": "user", "content": prompt}
        ], temperature=0.3)

        # Generate diff
        diff_html = generate_diff_html(text, cleaned)
        has_changes = text.strip() != cleaned.strip()

        return {
            'original_text': text,
            'cleaned_text': cleaned,
            'diff_html': diff_html,
            'has_changes': has_changes
        }

    except Exception as e:
        print(f"Cleanup error: {e}")
        return {
            'original_text': text,
            'cleaned_text': text,
            'diff_html': '',
            'has_changes': False,
            'error': str(e)
        }


def generate_diff_html(original: str, cleaned: str) -> str:
    """
    Generate HTML diff between original and cleaned text.

    Args:
        original: Original text
        cleaned: Cleaned text

    Returns:
        HTML string showing diff
    """
    original_lines = original.splitlines(keepends=True)
    cleaned_lines = cleaned.splitlines(keepends=True)

    differ = difflib.HtmlDiff(wrapcolumn=60)
    diff_table = differ.make_table(
        original_lines,
        cleaned_lines,
        fromdesc='Original',
        todesc='Cleaned',
        context=True,
        numlines=3
    )

    return diff_table


def generate_inline_diff(original: str, cleaned: str) -> str:
    """
    Generate inline diff (simpler format).

    Args:
        original: Original text
        cleaned: Cleaned text

    Returns:
        Text with inline diff markers
    """
    original_words = original.split()
    cleaned_words = cleaned.split()

    matcher = difflib.SequenceMatcher(None, original_words, cleaned_words)
    result = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == 'equal':
            result.extend(original_words[i1:i2])
        elif tag == 'replace':
            result.append(f'[-{" ".join(original_words[i1:i2])}-]')
            result.append(f'[+{" ".join(cleaned_words[j1:j2])}+]')
        elif tag == 'delete':
            result.append(f'[-{" ".join(original_words[i1:i2])}-]')
        elif tag == 'insert':
            result.append(f'[+{" ".join(cleaned_words[j1:j2])}+]')

    return ' '.join(result)
