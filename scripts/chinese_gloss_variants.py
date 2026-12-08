"""Closed English spelling/format evidence for review-only sense candidates.

This module does not normalize case, Unicode or whitespace. Callers supply
their already normalized English (kind, text) pairs and retain all sense,
metadata, usage-note and competition checks outside this module.
"""
import re
import unicodedata
from functools import lru_cache


RULES = frozenset(('exact', 'hyphen_phrase', 'ice_cream', 'approximate_date'))
_PAIR_FIELDS = frozenset(('kind', 'source', 'target', 'rule'))
_HYPHEN_PHRASES = {
    'computer human interface': 'computer-human interface',
    'room-service': 'room service',
}
_DATE = re.compile(
    r'(?P<prefix>c\.|circa|approx\.)'
    r'(?P<date> (?:[0-9]+ (?:CE|BCE)|'
    r'[0-9]+(?:st|nd|rd|th) century(?: (?:CE|BCE))?))'
)


def _token_character(char):
    """Word/compound characters, explicitly shared with the JS validator.

    Python/JavaScript word-boundary regexes disagree on Unicode. Letters,
    combining marks, numbers, dash punctuation, underscore and apostrophes
    all prevent a replacement in the middle of a token.
    """
    category = unicodedata.category(char)
    return category[0] in 'LMN' or category == 'Pd' or char in "_'’"


def _hyphen_phrase(text):
    return _HYPHEN_PHRASES.get(text, text)


def _ice_cream(text):
    def replace(match):
        start, end = match.span()
        if ((start and _token_character(text[start - 1])) or
                (end < len(text) and _token_character(text[end]))):
            return match[0]
        return 'ice cream'
    return re.sub('icecream', replace, text)


def _approximate_date(text):
    # Reject an unbalanced string, including an unmatched closing parenthesis
    # outside an otherwise valid-looking date. Nested balanced brackets work.
    depth = 0
    inside = []
    for char in text:
        inside.append(depth > 0)
        if char == '(':
            depth += 1
        elif char == ')':
            depth -= 1
            if depth < 0:
                return text
    if depth:
        return text

    def replace(match):
        start, end = match.span()
        if (not inside[start] or
                (start and (_token_character(text[start - 1]) or text[start - 1] == '.')) or
                (end < len(text) and _token_character(text[end]))):
            return match[0]
        # The date, era, century, enclosing qualifiers and punctuation remain
        # byte-for-byte unchanged. Only the approximate-date prefix changes.
        return 'ca.' + match['date']
    return _DATE.sub(replace, text)


_TRANSFORMS = (
    ('hyphen_phrase', _hyphen_phrase),
    ('ice_cream', _ice_cream),
    ('approximate_date', _approximate_date),
)


@lru_cache(maxsize=4096)
def variant_text(text):
    """Return a conservative canonical string, also for negative competition.

    Different rules may compose here so an ineligible or colliding sense can
    still block another proposal. Positive evidence is stricter: each changed
    pair must be explained by exactly one rule in ``gloss_pairs``.
    """
    for _, transform in _TRANSFORMS:
        text = transform(text)
    return text


def _indexed_pairs(pairs):
    if not isinstance(pairs, (list, tuple)) or not pairs:
        return None
    indexed = {}
    for pair in pairs:
        if (not isinstance(pair, (list, tuple)) or len(pair) != 2 or
                not all(isinstance(value, str) for value in pair)):
            return None
        kind, text = pair
        # Reject the union of Python and JavaScript whitespace differences;
        # Python \s already includes U+001C..1F/U+0085, while JS adds U+FEFF.
        # No input is rewritten: evidence must already have been normalized.
        if not text or re.sub(r'[\s\ufeff]+', ' ', unicodedata.normalize('NFC', text)).strip() != text:
            return None
        key = (kind, variant_text(text))
        # Do not collapse duplicate source glosses, spelling aliases, or
        # different target glosses into a smaller canonical set.
        if key in indexed:
            return None
        indexed[key] = (kind, text)
    return indexed


def gloss_pairs(source_pairs, target_pairs):
    """Build complete one-to-one evidence, or return None on any ambiguity.

    Both inputs must be complete nonempty English gloss collections. Kind is
    preserved exactly, canonical collisions are rejected in either direction,
    and an all-exact correspondence belongs to the existing matcher instead.
    """
    source = _indexed_pairs(source_pairs)
    target = _indexed_pairs(target_pairs)
    if source is None or target is None or source.keys() != target.keys():
        return None
    rows = []
    changed = False
    for key, (kind, left) in source.items():
        right = target[key][1]
        rule = 'exact'
        if left != right:
            matching = [name for name, transform in _TRANSFORMS
                        if transform(left) == transform(right)]
            if len(matching) != 1:
                return None
            rule = matching[0]
            changed = True
        rows.append({'kind': kind, 'source': left, 'target': right, 'rule': rule})
    if not changed:
        return None
    return sorted(rows, key=lambda row: tuple(row[field] for field in
                                             ('kind', 'source', 'target', 'rule')))


def valid_gloss_pairs(rows):
    """Validate strict, ordered evidence without trusting its claimed rules.

    This verifies the internal bijection. The caller must additionally compare
    both sides against the actual complete source and target English glosses.
    """
    if not isinstance(rows, list) or not rows:
        return False
    if any(not isinstance(row, dict) or set(row) != _PAIR_FIELDS or
           not all(isinstance(value, str) for value in row.values()) or
           row['rule'] not in RULES for row in rows):
        return False
    expected = gloss_pairs([(row['kind'], row['source']) for row in rows],
                           [(row['kind'], row['target']) for row in rows])
    return expected is not None and rows == expected
