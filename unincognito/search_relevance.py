"""Explicit search-score and subject-context admission rules."""
import math
import os
import re


def relevance_floor(value=None):
    try:
        result = float(os.getenv('UNINCOGNITO_MIN_RELEVANCE', '0.15') if value is None else value)
    except (TypeError, ValueError):
        raise ValueError('UNINCOGNITO_MIN_RELEVANCE must be a number between 0 and 1') from None
    if not math.isfinite(result) or not 0 <= result <= 1:
        raise ValueError('UNINCOGNITO_MIN_RELEVANCE must be a number between 0 and 1')
    return result


def search_score(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) and 0 <= value <= 1 else None


def quoted(value):
    return '"' + ' '.join(value.replace('"', ' ').split()) + '"'


def context_anchors(subject):
    context = (subject or {}).get('context', {})
    return list(dict.fromkeys(value.strip() for key in ('city', 'college', 'employer')
                             if isinstance(value := context.get(key), str) and value.strip()))


def context_matches(text, subject):
    words = set(re.findall(r'[^\W_]+', text.casefold(), re.UNICODE))
    expected = {word for anchor in context_anchors(subject)
                for word in re.findall(r'[^\W_]+', anchor.casefold(), re.UNICODE) if len(word) >= 3}
    return sorted(words & expected)
