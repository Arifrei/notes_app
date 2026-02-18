"""
Software Evaluation Note Processor
"""
import json
import re
from typing import Dict, Any, List, Optional, Tuple
from flask import current_app
from .openai_client import chat_json
from .preferences import enhance_prompt_with_preferences

LINE_LABELS = ('feature', 'pro', 'con', 'observation', 'other')
FALLBACK_LABEL = 'observation'

POSITIVE_PHRASES = (
    'good', 'great', 'excellent', 'clean', 'fast', 'easy', 'intuitive',
    'helpful', 'useful', 'robust', 'impressive', 'simple', 'reliable',
    'works well', 'well designed', 'love it', 'like it', 'just works',
    'awesome', 'polished', 'solid', 'powerful',
)
NEGATIVE_PHRASES = (
    'bad', 'poor', 'slow', 'clunky', 'confusing', 'frustrating',
    'annoying', 'broken', 'buggy', 'awkward', 'tedious', 'painful',
    'weak', 'busy',
    'unreliable', 'lacks', 'missing', 'limited', "doesn't have",
    "doesnt have", "can't", "cannot", "won't", 'fails', 'crashed',
    'unavailable', 'unsupported', 'hard to use', "doesn't work",
    "doesnt work", 'pain point', 'deal breaker', 'not ideal',
    'paywalled', 'locked behind', 'not visible',
)
FEATURE_PHRASES = (
    'has ', 'have ', 'supports', 'support ', 'includes', 'integrates',
    'integration', 'api', 'automation', 'workflow', 'reporting',
    'analytics', 'dashboard', 'export', 'import', 'sync', 'permissions',
    'custom fields', 'templates', 'mobile app',
)
UNCERTAINTY_PHRASES = (
    'i think', 'seems', 'seems like', 'might', 'maybe', 'supposedly',
    'probably', 'not sure', 'unclear',
)

SHORT_SECTION_TITLES = {
    'ui': 'UI / UX',
    'features': 'Features',
    'automations': 'Automations',
    'integrations': 'Integrations',
    'reporting': 'Reporting / Analytics',
    'pricing': 'Pricing',
    'performance': 'Performance / Reliability',
    'fit': 'Fit / Target Market',
    'other': 'Other',
}

TOPIC_ORDER = tuple(SHORT_SECTION_TITLES.keys())

SECTION_CONFIG = {
    'ui': {'title': 'UI / UX', 'subsections': {'facts': 'Facts', 'pros': 'Pros', 'issues': 'Issues', 'notes': 'Notes'}},
    'features': {'title': 'Features', 'subsections': {'supported': 'Supported', 'limitations': 'Limitations', 'notes': 'Notes'}},
    'integrations': {'title': 'Integrations', 'subsections': {'available': 'Available', 'missing': 'Missing / Limited', 'notes': 'Notes'}},
    'automations': {'title': 'Automation / Workflows', 'subsections': {'capabilities': 'Capabilities', 'gaps': 'Gaps', 'notes': 'Notes'}},
    'reporting': {'title': 'Reporting / Analytics', 'subsections': {'capabilities': 'Capabilities', 'gaps': 'Gaps', 'notes': 'Notes'}},
    'pricing': {'title': 'Pricing', 'subsections': {'structure': 'Structure / Tiers', 'concerns': 'Concerns', 'notes': 'Notes'}},
    'performance': {'title': 'Performance / Reliability', 'subsections': {'observations': 'Observations', 'problems': 'Problems', 'notes': 'Notes'}},
    'fit': {'title': 'Fit / Target Market', 'subsections': {'audiences': 'Audience / Market', 'use_cases': 'Best Use Cases', 'notes': 'Notes'}},
}

SECTION_ALIASES = {
    'ui_ux': 'ui',
    'automation': 'automations',
    'setup': 'fit',
    'overall': 'fit',
    'target_market': 'fit',
}

SUBSECTION_ALIASES = {
    'features': {
        'not_supported': 'limitations',
        'missing': 'limitations',
        'gaps': 'limitations',
        'cons': 'limitations',
    },
    'automations': {
        'supported': 'capabilities',
        'missing': 'gaps',
    },
    'reporting': {
        'supported': 'capabilities',
        'missing': 'gaps',
    },
    'pricing': {
        'limitations': 'concerns',
        'gaps': 'concerns',
        'missing': 'concerns',
    },
    'fit': {
        'target_market': 'audiences',
        'market': 'audiences',
        'pros': 'use_cases',
        'cons': 'notes',
    },
}

LINE_CLASSIFICATION_PROMPT = """Classify each line into one label:
feature, pro, con, observation, other.
Rules: keep meaning, no rewrite, label independently, if unsure use observation.
Return JSON with key "lines". Each item must include:
- line_number
- label (feature|pro|con|observation|other)
- confidence (0.0-1.0)
- reason
Lines JSON:
{lines_json}
"""

LINE_VERIFIER_PROMPT = """Verify low-confidence line labels.
Use labels: feature, pro, con, observation, other.
If unsure use observation.
Return JSON with same shape.
Lines JSON:
{lines_json}
"""

METADATA_PROMPT = """Extract metadata only.
Rules: software_name must be copied exactly from note text or null.
suggested_title must equal software_name.
categories optional.
Return JSON with keys: software_name, suggested_title, categories.
Note:
{text}
"""

FULL_STRUCTURE_PROMPT = """Extract structured sections from this software evaluation note.
Only use information present in text. Never invent.
Use this optional line-label hint list:
{line_hints}

Allowed sections:
- ui: facts/pros/issues/notes
- features: supported/limitations/notes
- integrations: available/missing/notes
- automations: capabilities/gaps/notes
- reporting: capabilities/gaps/notes
- performance: observations/problems/notes
- pricing: structure/concerns/notes
- fit: audiences/use_cases/notes

Return JSON:
Include keys software_name, suggested_title, sections, categories.
Omit empty sections/subsections.
Text:
{text}
"""

STATEMENT_SEGMENTATION_PROMPT = """Split each input line into statement units for a software evaluation note.
Goal: preserve meaning while deciding what belongs in one statement vs separate statements.

Rules:
1. Never invent information.
2. Keep tightly related clauses together (same thought).
3. Split unrelated points into separate statements.
4. Keep wording close to original text.
5. Keep statements concise and readable.

Input lines JSON:
{lines_json}

Return JSON:
{{
  "lines": [
    {{
      "source_index": 1,
      "statements": [
        {{
          "text": "statement text",
          "same_item_as_previous": false
        }}
      ]
    }}
  ]
}}
"""


def process_software_note(text: str) -> Dict[str, Any]:
    if not text or not text.strip():
        return {
            'software_name': None,
            'suggested_title': None,
            'sections': [],
            'categories': [],
            'line_classification': [],
            'processing_mode': 'short'
        }

    try:
        line_items = _extract_note_lines(text)
        line_classification = _classify_lines(line_items)
        short_mode = _is_short_note(text, line_items)

        if short_mode:
            metadata = _extract_metadata(text)
            sections = _build_short_sections(line_classification)
            return {
                'software_name': metadata.get('software_name'),
                'suggested_title': metadata.get('suggested_title'),
                'sections': sections,
                'categories': metadata.get('categories', []),
                'line_classification': line_classification,
                'processing_mode': 'short'
            }

        try:
            result = _extract_full_structure(text, line_classification)
        except Exception as e:
            print(f"Full software structure extraction failed, falling back to compact mode: {e}")
            metadata = _extract_metadata(text)
            return {
                'software_name': metadata.get('software_name'),
                'suggested_title': metadata.get('suggested_title'),
                'sections': _build_short_sections(line_classification),
                'categories': metadata.get('categories', []),
                'line_classification': line_classification,
                'processing_mode': 'short'
            }

        result['line_classification'] = line_classification
        result['processing_mode'] = 'full'
        return result
    except Exception as e:
        print(f"Software processing error: {e}")
        return {
            'software_name': None,
            'suggested_title': None,
            'sections': [],
            'categories': [],
            'line_classification': [],
            'processing_mode': 'short',
            'error': str(e)
        }


def _extract_note_lines(text: str) -> List[Dict[str, Any]]:
    """
    Extract atomic statements from note text.
    Uses sequential numbering so split clauses remain uniquely addressable.
    """
    raw_lines = text.splitlines()
    candidates: List[Dict[str, Any]] = []

    first_non_empty = None
    for i, raw in enumerate(raw_lines, start=1):
        if raw.strip():
            first_non_empty = i
            break

    for i, raw in enumerate(raw_lines, start=1):
        stripped = raw.strip()
        if not stripped:
            continue
        if first_non_empty == i and stripped.startswith('#'):
            continue

        cleaned = re.sub(r'^\s*(?:[-*]|\d+[.)])\s+', '', stripped)
        if not cleaned:
            continue

        explicit_topic, explicit_remainder = _extract_explicit_topic(cleaned)
        if explicit_topic and explicit_remainder:
            candidate_text = explicit_remainder
            forced_topic = explicit_topic
        else:
            candidate_text = cleaned
            forced_topic = None

        candidate_text = _strip_statement_wrappers(candidate_text)
        if not candidate_text:
            continue

        candidates.append({
            'source_index': len(candidates) + 1,
            'text': candidate_text,
            'forced_topic': forced_topic,
        })

    statements = _segment_note_candidates(candidates)

    out = []
    for idx, statement in enumerate(statements):
        out.append({
            'line_number': idx + 1,
            'text': statement['text'],
            'forced_topic': statement.get('forced_topic'),
            'group_id': statement.get('group_id')
        })
    return out


def _segment_note_candidates(candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not candidates:
        return []

    ai_segmented = _segment_note_candidates_ai(candidates)
    if ai_segmented:
        covered = {item.get('source_index') for item in ai_segmented if isinstance(item.get('source_index'), int)}
        if len(covered) == len(candidates):
            return sorted(ai_segmented, key=lambda item: (item.get('source_index', 0), item.get('group_id', 0)))
        # Fall back for any line the model skipped.
        max_group = max([int(item.get('group_id', 0)) for item in ai_segmented] + [0])
        for candidate in candidates:
            source_index = candidate.get('source_index')
            if source_index in covered:
                continue
            split_items = _split_atomic_statements(candidate.get('text', ''))
            for item in split_items:
                max_group += 1
                ai_segmented.append({
                    'text': item,
                    'forced_topic': candidate.get('forced_topic'),
                    'group_id': max_group,
                    'source_index': source_index,
                })
        return sorted(ai_segmented, key=lambda item: (item.get('source_index', 0), item.get('group_id', 0)))

    statements: List[Dict[str, Any]] = []
    group_counter = 0
    for candidate in candidates:
        split_items = _split_atomic_statements(candidate.get('text', ''))
        for item in split_items:
            group_counter += 1
            statements.append({
                'text': item,
                'forced_topic': candidate.get('forced_topic'),
                'group_id': group_counter,
                'source_index': candidate.get('source_index'),
            })
    return statements


def _segment_note_candidates_ai(candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not current_app.config.get('SOFTWARE_ENABLE_AI_SEGMENTATION', True):
        return []
    if not current_app.config.get('OPENAI_API_KEY'):
        return []

    payload = [{'source_index': c['source_index'], 'text': c['text']} for c in candidates]
    prompt = STATEMENT_SEGMENTATION_PROMPT.format(lines_json=json.dumps(payload, ensure_ascii=True))

    try:
        result = chat_json(
            [
                {"role": "system", "content": "Segment software-note lines into statement units. Return JSON only."},
                {"role": "user", "content": prompt},
            ],
            model=_get_model('SOFTWARE_SEGMENTATION_MODEL'),
            temperature=0.0,
        )
    except Exception as e:
        print(f"Software statement segmentation model error: {e}")
        return []

    if not isinstance(result, dict):
        return []
    model_lines = result.get('lines')
    if not isinstance(model_lines, list):
        return []

    index_to_candidate = {c['source_index']: c for c in candidates}
    statements: List[Dict[str, Any]] = []
    group_counter = 0

    for line in model_lines:
        if not isinstance(line, dict):
            continue
        source_index = line.get('source_index')
        if not isinstance(source_index, int):
            continue
        candidate = index_to_candidate.get(source_index)
        if not candidate:
            continue

        line_statements = line.get('statements')
        if not isinstance(line_statements, list):
            continue

        current_group = None
        for raw_statement in line_statements:
            if not isinstance(raw_statement, dict):
                continue
            raw_text = str(raw_statement.get('text', '')).strip()
            statement_text = _sanitize_segment_text(raw_text)
            if not statement_text:
                continue

            same_as_previous = bool(raw_statement.get('same_item_as_previous')) and current_group is not None
            if same_as_previous:
                group_id = current_group
            else:
                group_counter += 1
                group_id = group_counter
                current_group = group_id

            statements.append({
                'text': statement_text,
                'forced_topic': candidate.get('forced_topic'),
                'group_id': group_id,
                'source_index': source_index,
            })

    if not statements:
        return []

    return statements


def _split_atomic_statements(text: str) -> List[str]:
    """
    Split a line into atomic statements.
    Keeps splitting conservative while handling comma-heavy quick notes.
    """
    text = _strip_statement_wrappers(text)
    # Break sentence chains like "X. Y" into separate statements.
    text = re.sub(r'\.\s+(?=[A-Za-z])', '; ', text)
    chunks = re.split(r'[;,]+', text)
    statements: List[str] = []

    for chunk in chunks:
        chunk = chunk.strip()
        if not chunk:
            continue

        # Further split common connector phrases that often combine unrelated points.
        sub_chunks = re.split(
            r'\b(?:as well as|and also|however)\b',
            chunk,
            flags=re.IGNORECASE
        )
        for sub in sub_chunks:
            sub = sub.strip()
            if not sub:
                continue
            if re.match(r'^(which|that)\s+is\b', sub, flags=re.IGNORECASE):
                continue
            sub = re.sub(r'^(?:and|but|also)\s+', '', sub, flags=re.IGNORECASE)
            sub = _sanitize_segment_text(sub)
            if sub:
                statements.append(sub)

    return statements


def _strip_statement_wrappers(text: str) -> str:
    cleaned = text or ''
    cleaned = re.sub(
        r'^\s*(?:make\s+note|add|note|create\s+note|new\s+note)\s*[:,-]\s*',
        '',
        cleaned,
        flags=re.IGNORECASE
    )
    cleaned = re.sub(
        r'^\s*(?:user\s+feedback|feedback|notes?)\s+(?:on|about)\s+[A-Za-z0-9_.\-\s]{2,60}\s*:\s*',
        '',
        cleaned,
        flags=re.IGNORECASE
    )
    leading_subject = re.match(r'^\s*([A-Za-z0-9_.\-\s]{2,50})\s*:\s*(.+)$', cleaned)
    if leading_subject:
        candidate = leading_subject.group(1).strip()
        remainder = leading_subject.group(2).strip()
        if _looks_like_software_name_clause(candidate):
            cleaned = remainder
    return cleaned.strip()


def _sanitize_segment_text(text: str) -> str:
    if not text:
        return ''
    cleaned = re.sub(r'\s+', ' ', text.strip())
    cleaned = cleaned.strip(' .:-')
    return cleaned


def _looks_like_software_name_clause(text: str) -> bool:
    """Heuristic: first short noun-like clause is usually the product name."""
    clause = text.strip()
    if not clause:
        return False

    words = clause.split()
    if len(words) > 3:
        return False

    lower = clause.lower()
    if re.search(r'\b(can|cannot|has|have|with|without|missing|good|bad|weak|slow|fast|ui|ux|feature|pricing|performance|automation|integration|reporting|form|task|project)\b', lower):
        return False
    if re.search(r'^(only|no|not)\b', lower):
        return False

    return re.match(r'^[A-Za-z0-9_.\-\s]+$', clause) is not None


def _classify_lines(line_items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not line_items:
        return []

    threshold = _get_float_config('SOFTWARE_LINE_CONFIDENCE_THRESHOLD', 0.85)
    rule_map = {item['line_number']: _classify_line_rules(item['text']) for item in line_items}
    model_map = _classify_lines_model(line_items)

    merged: Dict[int, Dict[str, Any]] = {}
    verify_items: List[Dict[str, Any]] = []
    for item in line_items:
        line_no = item['line_number']
        merged_item = _merge_line_labels(item['text'], rule_map.get(line_no), model_map.get(line_no))
        merged[line_no] = merged_item
        if merged_item.get('disagreement') or merged_item['confidence'] < threshold:
            verify_items.append({
                'line_number': line_no,
                'text': item['text'],
                'label': merged_item['label'],
                'confidence': merged_item['confidence'],
                'reason': merged_item.get('reason', ''),
            })

    verify_map = _verify_lines_model(verify_items) if verify_items else {}

    out: List[Dict[str, Any]] = []
    for item in line_items:
        line_no = item['line_number']
        final_item = dict(merged[line_no])
        if line_no in verify_map:
            verified = verify_map[line_no]
            final_item['label'] = verified['label']
            final_item['confidence'] = verified['confidence']
            final_item['reason'] = verified.get('reason', '')
            final_item['source'] = 'verifier'
            final_item['disagreement'] = False

        needs_review = final_item['confidence'] < threshold
        if needs_review:
            final_item['label'] = FALLBACK_LABEL
            final_item['source'] = f"{final_item.get('source', 'model')}+fallback"

        topic, normalized_text = _infer_topic_and_text(
            item['text'],
            forced_topic=item.get('forced_topic')
        )

        out.append({
            'line_number': line_no,
            'text': normalized_text,
            'label': final_item['label'],
            'topic': topic,
            'group_id': item.get('group_id'),
            'confidence': round(final_item['confidence'], 3),
            'reason': final_item.get('reason', ''),
            'source': final_item.get('source', 'model'),
            'needs_review': needs_review
        })

    return out


def _classify_line_rules(text: str) -> Optional[Dict[str, Any]]:
    lower = text.lower().strip()
    if not lower:
        return None

    prefixes: Tuple[Tuple[str, str], ...] = (
        (r'^(pro|pros|advantage|advantages)\s*[:\-]\s*', 'pro'),
        (r'^(con|cons|issue|issues|drawback|drawbacks)\s*[:\-]\s*', 'con'),
        (r'^(feature|features|capability|capabilities)\s*[:\-]\s*', 'feature'),
        (r'^(observation|observations|note|notes)\s*[:\-]\s*', 'observation'),
    )
    for pattern, label in prefixes:
        if re.search(pattern, lower):
            return {'label': label, 'confidence': 0.99, 'reason': 'explicit prefix', 'source': 'rules', 'disagreement': False}

    pos_hits = _phrase_hits(lower, POSITIVE_PHRASES)
    neg_hits = _phrase_hits(lower, NEGATIVE_PHRASES)
    feat_hits = _phrase_hits(lower, FEATURE_PHRASES)
    uncertain_hits = _phrase_hits(lower, UNCERTAINTY_PHRASES)

    if lower.endswith('?'):
        return {'label': 'other', 'confidence': 0.88, 'reason': 'question', 'source': 'rules', 'disagreement': False}
    if re.search(r'^\d+\s*/\s*10\b', lower):
        return {'label': 'observation', 'confidence': 0.9, 'reason': 'rating', 'source': 'rules', 'disagreement': False}
    if re.search(r'^no\s+(?!issues?\b)', lower):
        return {'label': 'con', 'confidence': 0.99, 'reason': 'explicit absence', 'source': 'rules', 'disagreement': False}
    if re.search(r'^not\s+\w+', lower):
        return {'label': 'con', 'confidence': 0.9, 'reason': 'negation fragment', 'source': 'rules', 'disagreement': False}
    if re.search(r'\bonly create\b', lower):
        return {'label': 'con', 'confidence': 0.99, 'reason': 'restricted outcome', 'source': 'rules', 'disagreement': False}
    if re.search(r'\bcan only\b', lower):
        return {'label': 'con', 'confidence': 0.99, 'reason': 'hard limitation', 'source': 'rules', 'disagreement': False}
    if re.search(r'\bonly\b.*\b(paid|license|plan|tier|users?|seats?)\b', lower):
        return {'label': 'con', 'confidence': 0.99, 'reason': 'paywall/plan restriction', 'source': 'rules', 'disagreement': False}
    if re.search(r'^only\s+(tasks?|projects?|forms?|users?|seats?|yearly|monthly|\d+)\b', lower):
        return {'label': 'con', 'confidence': 0.99, 'reason': 'single-option constraint', 'source': 'rules', 'disagreement': False}
    if re.search(r'^only\s+', lower):
        return {'label': 'con', 'confidence': 0.9, 'reason': 'single-option constraint', 'source': 'rules', 'disagreement': False}
    if re.search(r'\bonly\b', lower) and re.search(r'\b(can|allows?|supports?|works?)\b', lower):
        return {'label': 'con', 'confidence': 0.86, 'reason': 'constrained capability', 'source': 'rules', 'disagreement': False}
    if neg_hits > 0 and pos_hits == 0:
        return {'label': 'con', 'confidence': 0.92 if neg_hits > 1 else 0.88, 'reason': 'negative cues', 'source': 'rules', 'disagreement': False}
    if pos_hits > 0 and neg_hits == 0:
        return {'label': 'pro', 'confidence': 0.92 if pos_hits > 1 else 0.88, 'reason': 'positive cues', 'source': 'rules', 'disagreement': False}
    if re.search(r'\b(can|allows?|supports?|includes?|has|integrates?)\b', lower) and neg_hits == 0:
        return {'label': 'feature', 'confidence': 0.86, 'reason': 'capability statement', 'source': 'rules', 'disagreement': False}
    if re.search(r'\b(states?|shows?|displays?|mentions?|lists?|indicates?)\b', lower):
        return {'label': 'observation', 'confidence': 0.86, 'reason': 'factual observation', 'source': 'rules', 'disagreement': False}
    if feat_hits > 0 and pos_hits == 0 and neg_hits == 0:
        return {'label': 'feature', 'confidence': 0.87, 'reason': 'feature cues', 'source': 'rules', 'disagreement': False}
    if uncertain_hits > 0:
        return {'label': 'observation', 'confidence': 0.87, 'reason': 'uncertainty', 'source': 'rules', 'disagreement': False}
    return None


def _phrase_hits(text: str, phrases: Tuple[str, ...]) -> int:
    hits = 0
    for phrase in phrases:
        if ' ' in phrase:
            if phrase in text:
                hits += 1
        else:
            if re.search(rf'\b{re.escape(phrase)}\b', text):
                hits += 1
    return hits


def _classify_lines_model(line_items: List[Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
    if not current_app.config.get('OPENAI_API_KEY'):
        return {}
    payload = [{'line_number': i['line_number'], 'text': i['text']} for i in line_items]
    try:
        result = chat_json(
            [
                {"role": "system", "content": "Classify software note lines. JSON only."},
                {"role": "user", "content": LINE_CLASSIFICATION_PROMPT.format(lines_json=json.dumps(payload, ensure_ascii=True))}
            ],
            model=_get_model('SOFTWARE_LINE_CLASSIFIER_MODEL'),
            temperature=0.0
        )
    except Exception as e:
        print(f"Software line classification model error: {e}")
        return {}
    return _normalize_line_model_output(result.get('lines', []))


def _verify_lines_model(lines: List[Dict[str, Any]]) -> Dict[int, Dict[str, Any]]:
    if not current_app.config.get('OPENAI_API_KEY'):
        return {}
    try:
        result = chat_json(
            [
                {"role": "system", "content": "Verify line labels conservatively. JSON only."},
                {"role": "user", "content": LINE_VERIFIER_PROMPT.format(lines_json=json.dumps(lines, ensure_ascii=True))}
            ],
            model=_get_model('SOFTWARE_LINE_VERIFIER_MODEL'),
            temperature=0.0
        )
    except Exception as e:
        print(f"Software line verifier model error: {e}")
        return {}
    return _normalize_line_model_output(result.get('lines', []))


def _normalize_line_model_output(items: Any) -> Dict[int, Dict[str, Any]]:
    out: Dict[int, Dict[str, Any]] = {}
    if not isinstance(items, list):
        return out

    for item in items:
        if not isinstance(item, dict):
            continue
        line_no = item.get('line_number')
        if not isinstance(line_no, int):
            continue
        label = item.get('label')
        if label not in LINE_LABELS:
            label = FALLBACK_LABEL
        try:
            conf = float(item.get('confidence', 0.5))
        except (TypeError, ValueError):
            conf = 0.5
        out[line_no] = {
            'label': label,
            'confidence': max(0.0, min(1.0, conf)),
            'reason': str(item.get('reason', '')),
            'source': 'model',
            'disagreement': False
        }

    return out


def _merge_line_labels(
    text: str,
    rule_result: Optional[Dict[str, Any]],
    model_result: Optional[Dict[str, Any]]
) -> Dict[str, Any]:
    if rule_result and rule_result.get('confidence', 0.0) >= 0.98:
        return dict(rule_result)
    if rule_result and not model_result:
        return dict(rule_result)
    if model_result and not rule_result:
        return dict(model_result)
    if not rule_result and not model_result:
        return {
            'label': FALLBACK_LABEL,
            'confidence': 0.5,
            'reason': 'no classifier output',
            'source': 'fallback',
            'disagreement': False
        }

    assert rule_result is not None
    assert model_result is not None

    if rule_result['label'] == model_result['label']:
        return {
            'label': rule_result['label'],
            'confidence': max(rule_result['confidence'], model_result['confidence']),
            'reason': model_result.get('reason') or rule_result.get('reason', ''),
            'source': 'rules+model',
            'disagreement': False
        }

    pick_rule = rule_result['confidence'] >= model_result['confidence']
    picked = dict(rule_result if pick_rule else model_result)
    picked['source'] = 'rules' if pick_rule else 'model'
    picked['disagreement'] = True
    picked['reason'] = picked.get('reason') or f"rule/model disagreement: {text[:80]}"
    return picked


def _is_short_note(text: str, line_items: List[Dict[str, Any]]) -> bool:
    max_lines = _get_int_config('SOFTWARE_SHORT_NOTE_MAX_LINES', 8)
    max_chars = _get_int_config('SOFTWARE_SHORT_NOTE_MAX_CHARS', 600)
    stripped = text.strip()
    if not line_items:
        return True

    topic_set = set()
    for item in line_items:
        topic, _ = _infer_topic_and_text(item.get('text', ''), forced_topic=item.get('forced_topic'))
        if topic != 'other':
            topic_set.add(topic)

    explicit_structure_hits = len(re.findall(
        r'^\s*(?:#{1,3}\s+|(?:ui|ui/ux|ux|features?|integrations?|automation|automations|workflows?|reporting|analytics|pricing|performance|fit|target market)\s*:)',
        text,
        flags=re.IGNORECASE | re.MULTILINE
    ))
    reasoning_hits = len(re.findall(
        r'\b(?:however|although|whereas|tradeoff|because|therefore|overall|summary|recommend|verdict|decision|compared to|versus)\b',
        stripped.lower()
    ))

    # Long-form intent signals
    if explicit_structure_hits >= 2:
        return False
    if len(topic_set) >= 5 and len(line_items) >= 5:
        return False
    if reasoning_hits >= 3 and len(line_items) >= 4:
        return False

    # Baseline hard limits remain configurable.
    if len(line_items) > max_lines or len(stripped) > max_chars:
        return False

    # Compact capture notes stay short.
    if len(line_items) <= 3 and len(topic_set) <= 2:
        return True
    if len(topic_set) <= 3 and reasoning_hits <= 1 and explicit_structure_hits == 0:
        return True

    # Medium density notes with many distinct topics should expand.
    if len(topic_set) >= 4 and len(line_items) >= 4:
        return False

    return len(stripped) <= int(max_chars * 0.85)


def _extract_metadata(text: str) -> Dict[str, Any]:
    explicit_name = _extract_explicit_software_name(text)
    if not current_app.config.get('OPENAI_API_KEY'):
        guessed = explicit_name or _guess_software_name(text)
        return {'software_name': guessed, 'suggested_title': guessed, 'categories': []}
    prompt = enhance_prompt_with_preferences(METADATA_PROMPT.format(text=text[:3000]))
    try:
        result = chat_json(
            [
                {"role": "system", "content": "Extract software metadata. JSON only."},
                {"role": "user", "content": prompt}
            ],
            model=_get_model('SOFTWARE_METADATA_MODEL'),
            temperature=0.0
        )
    except Exception as e:
        print(f"Software metadata extraction error: {e}")
        guessed = explicit_name or _guess_software_name(text)
        return {'software_name': guessed, 'suggested_title': guessed, 'categories': []}

    software_name = result.get('software_name')
    if software_name is not None and not isinstance(software_name, str):
        software_name = None
    if isinstance(software_name, str):
        software_name = software_name.strip() or None
    if software_name and not _looks_like_software_name_clause(software_name):
        software_name = None

    suggested_title = result.get('suggested_title')
    if suggested_title is not None and not isinstance(suggested_title, str):
        suggested_title = None
    if isinstance(suggested_title, str):
        suggested_title = suggested_title.strip() or None
    if suggested_title and not _looks_like_software_name_clause(suggested_title):
        suggested_title = None

    if explicit_name:
        software_name = explicit_name
        suggested_title = explicit_name

    if software_name and suggested_title and software_name != suggested_title:
        suggested_title = software_name
    if not software_name:
        software_name = explicit_name or _guess_software_name(text)
    if not suggested_title:
        suggested_title = software_name
    if not software_name and not suggested_title:
        guessed = explicit_name or _guess_software_name(text)
        software_name = guessed
        suggested_title = guessed

    categories = result.get('categories', [])
    if not isinstance(categories, list):
        categories = []
    categories = [str(c).strip() for c in categories if str(c).strip()][:5]

    return {
        'software_name': software_name,
        'suggested_title': suggested_title,
        'categories': categories
    }


def _guess_software_name(text: str) -> Optional[str]:
    explicit = _extract_explicit_software_name(text)
    if explicit:
        return explicit

    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        command_match = re.match(
            r'^\s*(?:make\s+note|add|note|create\s+note|new\s+note)\s*[:,-]\s*([^,;]+)',
            stripped,
            flags=re.IGNORECASE
        )
        if command_match:
            candidate = command_match.group(1).strip()
            if _looks_like_software_name_clause(candidate):
                return candidate[:120]
        if stripped.startswith('#'):
            candidate = stripped.lstrip('#').strip()
            return candidate[:120] if candidate else None
        if ',' in stripped or ';' in stripped:
            first_clause = re.split(r'[;,]', stripped, maxsplit=1)[0].strip()
            first_clause = re.sub(
                r'^\s*(?:make\s+note|add|note|create\s+note|new\s+note)\s*[:,-]\s*',
                '',
                first_clause,
                flags=re.IGNORECASE
            ).strip()
            if _looks_like_software_name_clause(first_clause):
                return first_clause[:120]
        if len(stripped) <= 80 and ':' not in stripped and not stripped.endswith('?') and _looks_like_software_name_clause(stripped):
            return stripped[:120]
        break
    return None


def _extract_explicit_software_name(text: str) -> Optional[str]:
    """Extract software name only from explicit markers (never destructive)."""
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue

        if stripped.startswith('#'):
            candidate = stripped.lstrip('#').strip()
            return candidate[:120] if candidate else None

        match = re.match(
            r'^\s*(?:software|app|tool|product|platform)\s*[:\-]\s*(.+?)\s*$',
            stripped,
            flags=re.IGNORECASE
        )
        if match:
            candidate = match.group(1).strip()
            return candidate[:120] if candidate else None

        command_match = re.match(
            r'^\s*(?:add\s+software\s+note|software\s+note)\s*[:\-]\s*([^,;]+)',
            stripped,
            flags=re.IGNORECASE
        )
        if command_match:
            candidate = command_match.group(1).strip()
            if _looks_like_software_name_clause(candidate):
                return candidate[:120]

        feedback_match = re.match(
            r'^\s*(?:user\s+feedback|feedback|notes?)\s+(?:on|about)\s+(.+?)\s*:\s*(.+)$',
            stripped,
            flags=re.IGNORECASE
        )
        if feedback_match:
            candidate = feedback_match.group(1).strip()
            if _looks_like_software_name_clause(candidate):
                return candidate[:120]

        break
    return None


def _build_short_sections(line_classification: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, Any]]] = {topic: [] for topic in TOPIC_ORDER}

    for item in line_classification:
        topic = item.get('topic', 'other')
        if topic not in grouped:
            topic = 'other'
        text = item.get('text', '').strip()
        if not text:
            continue
        if topic == 'other' and item.get('label') in ('observation', 'other') and _looks_like_software_name_clause(text):
            continue
        entry = {
            'text': text,
            'label': item.get('label', FALLBACK_LABEL),
            'group_id': item.get('group_id'),
        }
        grouped[topic].append(entry)

        for extra_topic in _infer_secondary_topics(text, topic):
            grouped[extra_topic].append(dict(entry))

    sections: List[Dict[str, Any]] = []
    for topic in TOPIC_ORDER:
        entries = _merge_topic_entries(grouped[topic], topic)
        if not entries:
            continue

        formatted = _format_topic_entries(entries, topic)
        if not formatted:
            continue

        sections.append({
            'type': topic,
            'title': SHORT_SECTION_TITLES[topic],
            'content': _to_bullets(formatted)
        })

    return sections


def _merge_topic_entries(entries: List[Dict[str, Any]], topic: str) -> List[Dict[str, Any]]:
    """Merge short continuation fragments into the previous bullet."""
    merged: List[Dict[str, Any]] = []

    for entry in entries:
        text = entry.get('text', '').strip()
        if not text:
            continue

        label = entry.get('label', FALLBACK_LABEL)
        group_id = entry.get('group_id')
        if merged and group_id is not None and group_id == merged[-1].get('group_id'):
            merged[-1]['text'] = _join_fragments(merged[-1]['text'], text)
            if label == 'con':
                merged[-1]['label'] = 'con'
            continue
        if merged and _is_continuation_fragment(text):
            merged[-1]['text'] = _join_fragments(merged[-1]['text'], text)
            # Keep negative signal if continuation is clearly a con.
            if label == 'con':
                merged[-1]['label'] = 'con'
            continue
        if merged and _should_merge_same_thought(merged[-1], {'text': text, 'label': label}, topic):
            merged[-1]['text'] = _join_fragments(merged[-1]['text'], text)
            if label == 'con':
                merged[-1]['label'] = 'con'
            continue

        merged.append({'text': text, 'label': label, 'group_id': group_id})

    return merged


def _is_continuation_fragment(text: str) -> bool:
    """Return True when a clause is likely a continuation of the previous line."""
    lower = text.strip().lower()
    if re.match(r'^(only|and|but|or|except|instead|rather|just|also)\b', lower):
        return True
    if re.match(r'^(?:not|no)\s+\w+(?:\s+\w+)?$', lower):
        return True
    if re.match(r'^(they|it|this|that)\s+(only|can only|cannot|can\'t)\b', lower):
        return True
    return False


def _join_fragments(previous: str, current: str) -> str:
    """Join continuation fragment into one sentence-like bullet."""
    prev = previous.strip().rstrip(' .;')
    cur = current.strip().lstrip(',; ')
    if re.match(r'^(and|but|or)\b', cur, flags=re.IGNORECASE):
        return f"{prev}, {cur}"
    return f"{prev}; {cur}"


def _format_topic_entries(entries: List[Dict[str, Any]], topic: str) -> List[str]:
    """Format topic entries in plain concise bullets."""
    out: List[str] = []
    seen = set()
    for entry in entries:
        text = entry.get('text', '').strip()
        if not text:
            continue
        rendered = _rewrite_entry_text(text, entry.get('label', FALLBACK_LABEL), topic)

        key = rendered.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(rendered)

    return out


def _should_merge_same_thought(previous: Dict[str, Any], current: Dict[str, Any], topic: str) -> bool:
    """Merge adjacent bullets only when they are clearly one thought."""
    if topic != 'ui':
        return False
    if previous.get('label') != 'con' or current.get('label') != 'con':
        return False

    prev = previous.get('text', '').lower()
    cur = current.get('text', '').lower()

    prev_ui = bool(re.search(r'\b(ui|ux|interface|layout|sidebar)\b', prev))
    cur_ui = bool(re.search(r'\b(ui|ux|interface|layout|sidebar|intuitive|confusing|display)\b', cur))
    cur_is_quality_desc = bool(re.search(r'\b(not intuitive|confusing|clunky|awkward|busy)\b', cur))

    return prev_ui and cur_ui and cur_is_quality_desc


def _rewrite_entry_text(text: str, label: str, topic: str) -> str:
    """Light rewrite for clearer bullets without over-structuring."""
    rewritten = re.sub(r'\s+', ' ', text.strip())

    typo_map = {
        'obviuos': 'obvious',
        'obvius': 'obvious',
        'intutitive': 'intuitive',
        'intutive': 'intuitive',
    }
    for wrong, right in typo_map.items():
        rewritten = re.sub(rf'\b{wrong}\b', right, rewritten, flags=re.IGNORECASE)

    if topic == 'ui':
        ui_parts = [part.strip() for part in rewritten.split(';') if part.strip()]
        rewritten = '; '.join(_rewrite_ui_fragment(part) for part in ui_parts)

    if label == 'con' and re.match(r'^(no|not|cannot|can\'t)\b', rewritten, flags=re.IGNORECASE):
        rewritten = _capitalize_phrase(rewritten)
    elif re.match(r'^(very|bad|weak|poor)\b', rewritten, flags=re.IGNORECASE):
        rewritten = _capitalize_phrase(rewritten)

    return rewritten.rstrip(' .;')


def _capitalize_phrase(text: str) -> str:
    if not text:
        return text
    return text[0].upper() + text[1:]


def _rewrite_ui_fragment(fragment: str) -> str:
    rewritten = fragment
    rewritten = re.sub(
        r'^(very\s+)?weak\s+ui(?:/ux)?$',
        lambda m: f"UI is {'very ' if m.group(1) else ''}weak",
        rewritten,
        flags=re.IGNORECASE
    )
    rewritten = re.sub(
        r'^bad\s+ui(?:/ux)?$',
        'UI is poor',
        rewritten,
        flags=re.IGNORECASE
    )
    rewritten = re.sub(
        r'^not intuitive\s+(.+?)\s+display(\s+at all)?$',
        lambda m: f"{_normalize_display_subject(m.group(1))} display is not intuitive{m.group(2) or ''}",
        rewritten,
        flags=re.IGNORECASE
    )
    rewritten = re.sub(
        r'^(.+?)\s+display\s+not\s+intuitive(\s+at all)?$',
        lambda m: f"{_normalize_display_subject(m.group(1))} display is not intuitive{m.group(2) or ''}",
        rewritten,
        flags=re.IGNORECASE
    )
    return rewritten


def _normalize_display_subject(subject: str) -> str:
    normalized = subject.strip()
    singular_map = {
        'projects': 'Project',
        'tasks': 'Task',
        'forms': 'Form',
    }
    lower = normalized.lower()
    if lower in singular_map:
        return singular_map[lower]
    return _capitalize_phrase(normalized)


def _infer_topic_and_text(text: str, forced_topic: Optional[str] = None) -> Tuple[str, str]:
    """Infer topic and normalize explicit topic prefixes from a statement."""
    raw = text.strip()
    if not raw:
        return 'other', raw

    rule_label = _classify_line_rules(raw)
    rule_label_name = rule_label.get('label') if isinstance(rule_label, dict) else None

    if forced_topic in SHORT_SECTION_TITLES:
        inferred = _infer_topic_from_keywords(raw, label=rule_label_name)
        if inferred not in ('other', forced_topic):
            return inferred, raw
        return forced_topic, raw

    explicit_topic, remainder = _extract_explicit_topic(raw)
    if explicit_topic:
        normalized = remainder.strip() if remainder else raw
        if not normalized:
            normalized = raw
        inferred = _infer_topic_from_keywords(normalized, label=rule_label_name)
        if inferred not in ('other', explicit_topic):
            return inferred, normalized
        return explicit_topic, normalized

    inferred = _infer_topic_from_keywords(raw, label=rule_label_name)
    if inferred != 'other':
        return inferred, raw

    if rule_label and rule_label_name in ('feature', 'pro', 'con'):
        return 'features', raw
    return 'other', raw


def _infer_topic_from_keywords(raw: str, label: Optional[str] = None) -> str:
    lower = raw.lower()

    scores = {topic: 0 for topic in TOPIC_ORDER}

    if _looks_like_pricing_statement(lower):
        scores['pricing'] += 8
    if _looks_like_fit_statement(lower):
        scores['fit'] += 7

    if re.search(r'\b(ui|ux|sidebar|layout|interface|usability|intuitive|onboarding|navigation|keyboard shortcuts?)\b', lower):
        scores['ui'] += 6
    if re.search(r'\b(simple|clean|clear|clunky|confusing|busy|dense)\b', lower):
        scores['ui'] += 2

    if re.search(r'\b(automation|automations|automate|trigger|triggers|rule engine|rules engine|if this then that|ifttt)\b', lower):
        scores['automations'] += 6
    if re.search(r'\bworkflows?\b', lower):
        if re.search(r'\b(automation|automate|trigger|rule)\b', lower):
            scores['automations'] += 4
        else:
            scores['features'] += 2

    if re.search(r'\breport\w*\b|\banalytics\b|\bdashboard(s)?\b', lower):
        scores['reporting'] += 6
    if re.search(r'\b(integration|integrations|api|webhook|sync|slack|gmail|teams integration)\b', lower):
        scores['integrations'] += 6
    if re.search(r'\b(slow|latency|lag|crash|crashes|stability|stable|performance|reliability|responsive|fast)\b', lower):
        scores['performance'] += 6
    if re.search(r'\b(form|forms|subtask|subtasks|task|tasks|project|projects|checkout|feature|features|capability|capabilities|collaboration|collaborate|client portal|portal|schema|view|views|permissions?)\b', lower):
        scores['features'] += 5

    if label == 'feature':
        scores['features'] += 3
    if label in ('pro', 'con'):
        # Pros/cons usually map to a concrete product area, often features.
        scores['features'] += 1

    scored = [(topic, score) for topic, score in scores.items() if topic != 'other' and score > 0]
    if not scored:
        return 'other'

    scored.sort(key=lambda item: item[1], reverse=True)
    top_topic, top_score = scored[0]
    second_score = scored[1][1] if len(scored) > 1 else 0

    if top_score <= 1:
        return 'other'
    if top_topic == 'automations' and second_score >= top_score:
        # Avoid over-routing generic "workflow" statements into automations.
        top_topic = scored[1][0]

    return top_topic


def _infer_secondary_topics(text: str, primary_topic: str) -> List[str]:
    """Add limited secondary routing for mixed short clauses."""
    lower = (text or '').lower()
    extras: List[str] = []

    if primary_topic == 'ui' and re.search(r'\b(fast|stable|stability|performance|reliability|lag|latency|crash)\b', lower):
        extras.append('performance')
    if primary_topic == 'ui' and _looks_like_fit_statement(lower):
        extras.append('fit')
    if primary_topic in {'performance', 'features'} and re.search(r'\b(automation|automations|automate|trigger|rule)\b', lower):
        extras.append('automations')
    if primary_topic == 'fit' and re.search(r'\b(ui|ux|interface|layout|usability|intuitive|dense|clunky|confusing)\b', lower):
        extras.append('ui')
    if primary_topic == 'features' and re.search(r'\b(report\w*|analytics|dashboard)\b', lower):
        extras.append('reporting')

    seen = set()
    out = []
    for topic in extras:
        if topic != primary_topic and topic in TOPIC_ORDER and topic not in seen:
            seen.add(topic)
            out.append(topic)
    return out


def _looks_like_fit_statement(lower: str) -> bool:
    if re.search(r'\b(not|less)\s+ideal\s+for\b', lower):
        return True
    if re.search(r'\b(ideal|best|better|suited|geared|fit|works?)\s+for\b', lower):
        return True
    if re.search(r'\bfor\s+(?:small|mid|large|enterprise|agency|agencies|retail|ops|support|product|engineering|non-technical)\s+teams?\b', lower):
        return True
    if re.search(r'\b(target market|audience|positioning)\b', lower):
        return True
    if re.search(r'\b(enterprise|smb|small business|startup|agency|agencies|retail|restaurants?)\b', lower):
        return True
    return False


def _looks_like_pricing_statement(lower: str) -> bool:
    """Pricing cues should be specific enough to avoid false positives like 'user feedback'."""
    if re.search(
        r'\b(pric\w*|plan|license|billing|subscription|yearly|monthly|per month|per year|cost|increment\w*|pay|paid|tier)\b',
        lower
    ):
        return True

    if re.search(r'\b(users?|seats?)\b', lower):
        if re.search(
            r'\b(only|limit|limited|max|minimum|per|each|included|include|up to|additional|extra|plan|tier|paid|free)\b',
            lower
        ):
            return True

    return False


def _extract_explicit_topic(text: str) -> Tuple[Optional[str], Optional[str]]:
    """
    Parse explicit prefixes like 'UI: ...' and map them to topic keys.
    """
    match = re.match(r'^\s*([A-Za-z /-]+)\s*:\s*(.+?)\s*$', text)
    if not match:
        return None, None

    prefix = match.group(1).strip().lower()
    remainder = match.group(2).strip()

    topic_map = {
        'ui': 'ui',
        'ui/ux': 'ui',
        'ux': 'ui',
        'usability': 'ui',
        'setup': 'ui',
        'forms': 'features',
        'form': 'features',
        'features': 'features',
        'feature': 'features',
        'core features': 'features',
        'paid features': 'features',
        'automations': 'automations',
        'automation': 'automations',
        'workflows': 'automations',
        'workflow': 'automations',
        'pricing': 'pricing',
        'price': 'pricing',
        'integrations': 'integrations',
        'integration': 'integrations',
        'reporting': 'reporting',
        'analytics': 'reporting',
        'performance': 'performance',
        'reliability': 'performance',
        'target market': 'fit',
        'audience': 'fit',
        'positioning': 'fit',
        'fit': 'fit',
        'overall': 'fit',
    }

    return topic_map.get(prefix), remainder


def _extract_full_structure(text: str, line_classification: List[Dict[str, Any]]) -> Dict[str, Any]:
    hints = _format_line_hints(line_classification)
    prompt = enhance_prompt_with_preferences(FULL_STRUCTURE_PROMPT.format(text=text, line_hints=hints))

    result = chat_json(
        [
            {"role": "system", "content": "Extract software note structure conservatively. JSON only."},
            {"role": "user", "content": prompt}
        ],
        model=_get_model('SOFTWARE_STRUCTURE_MODEL'),
        temperature=0.0
    )

    categories = result.get('categories', [])
    if not isinstance(categories, list):
        categories = []
    categories = [str(c).strip() for c in categories if str(c).strip()][:8]

    return {
        'software_name': result.get('software_name'),
        'suggested_title': result.get('suggested_title'),
        'sections': _normalize_full_sections(result.get('sections', {})),
        'categories': categories
    }


def _normalize_full_sections(raw_sections: Any) -> List[Dict[str, Any]]:
    sections: List[Dict[str, Any]] = []
    if not isinstance(raw_sections, dict):
        return sections

    canonical_sections: Dict[str, Dict[str, Any]] = {}
    for raw_key, raw_value in raw_sections.items():
        canonical_key = SECTION_ALIASES.get(raw_key, raw_key)
        if canonical_key not in SECTION_CONFIG:
            continue
        if not isinstance(raw_value, dict):
            continue
        existing = canonical_sections.get(canonical_key)
        if not existing:
            canonical_sections[canonical_key] = dict(raw_value)
        else:
            existing.update({k: v for k, v in raw_value.items() if k not in existing or not existing.get(k)})

    for section_key, section_info in SECTION_CONFIG.items():
        raw_section = canonical_sections.get(section_key, {})
        if not raw_section or not isinstance(raw_section, dict):
            continue

        subsections = []
        for subsection_key, subsection_title in section_info['subsections'].items():
            content = raw_section.get(subsection_key)
            if content is None:
                alias_map = SUBSECTION_ALIASES.get(section_key, {})
                for alias_key, canonical_subsection in alias_map.items():
                    if canonical_subsection == subsection_key and raw_section.get(alias_key) is not None:
                        content = raw_section.get(alias_key)
                        break

            if isinstance(content, list):
                content = _to_bullets([str(x).strip() for x in content if str(x).strip()])
            if content and isinstance(content, str):
                cleaned = content.strip()
                if cleaned and cleaned.lower() != 'null':
                    subsections.append({
                        'type': subsection_key,
                        'title': subsection_title,
                        'content': cleaned
                    })

        if subsections:
            sections.append({
                'type': section_key,
                'title': section_info['title'],
                'subsections': subsections
            })

    return sections


def _format_line_hints(line_classification: List[Dict[str, Any]]) -> str:
    if not line_classification:
        return "No line hints."
    return '\n'.join(
        f"{item.get('line_number')}. [{item.get('label', FALLBACK_LABEL)}] "
        f"({item.get('confidence', 0.0):.2f}) {item.get('text', '')}"
        for item in line_classification
    )


def _to_bullets(items: List[str]) -> str:
    return '\n'.join(f"- {item}" for item in items)


def _dedupe_preserve_order(items: List[str]) -> List[str]:
    seen = set()
    out = []
    for item in items:
        key = item.strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def _get_model(config_key: str) -> str:
    return current_app.config.get(config_key, current_app.config.get('CHAT_MODEL', 'gpt-4.1'))


def _get_int_config(config_key: str, default: int) -> int:
    value = current_app.config.get(config_key, default)
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _get_float_config(config_key: str, default: float) -> float:
    value = current_app.config.get(config_key, default)
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def generate_display_text(sections: List[Dict]) -> str:
    if not sections:
        return ''

    parts = []
    for section in sections:
        title = section.get('title') or section.get('section_title') or section.get('type', 'Section')
        section_parts = [f"## {title}"]

        subsections = section.get('subsections', [])
        if isinstance(subsections, list) and subsections:
            for subsection in subsections:
                sub_title = subsection.get('title') or subsection.get('type', 'Notes')
                sub_content = subsection.get('content', '').strip()
                if sub_content:
                    section_parts.append(f"### {sub_title}\n{sub_content}")
        else:
            content = section.get('content', '')
            if isinstance(content, str) and content.strip():
                section_parts.append(content.strip())

        if len(section_parts) > 1:
            parts.append('\n'.join(section_parts))

    return '\n\n'.join(parts)
