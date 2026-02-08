"""
User Preferences Prompt Builder
Injects learned preferences into AI prompts.
"""
from typing import Optional
from services.learning_service import LearningService


def get_user_preferences_section() -> str:
    """
    Get user preferences formatted for prompt injection.

    Returns:
        Formatted preference section or empty string
    """
    return LearningService.get_preferences_prompt()


def enhance_prompt_with_preferences(base_prompt: str) -> str:
    """
    Enhance a prompt with user preferences if available.

    Args:
        base_prompt: Original prompt

    Returns:
        Enhanced prompt with preferences appended
    """
    preferences = get_user_preferences_section()
    if not preferences:
        return base_prompt

    return f"{base_prompt}\n\n{preferences}"


def get_title_style_hint() -> Optional[str]:
    """Get hint about user's title style preference."""
    preferences = LearningService.get_preferences()

    for pref in preferences:
        if pref['preference_type'] == 'title_style' and pref['confidence'] >= 0.6:
            return pref['rule']

    return None


def get_category_mappings() -> dict:
    """Get category preference mappings."""
    preferences = LearningService.get_preferences()
    mappings = {}

    for pref in preferences:
        if pref['preference_type'] == 'category_bias' and pref['confidence'] >= 0.5:
            # Parse rule like 'Prefer "X" over "Y"'
            rule = pref['rule']
            if 'Prefer "' in rule and '" over "' in rule:
                try:
                    parts = rule.split('"')
                    preferred = parts[1]
                    original = parts[3]
                    mappings[original.lower()] = preferred
                except:
                    pass

    return mappings
