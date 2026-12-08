"""Evidence-based Chinese sense proposals; never publish them as aligned glosses.

Ranking includes blocked and already occupied senses. A proposal must win in
both directions, retain its usage context, and survive split/merge checks.
"""
import re
import unicodedata
from fractions import Fraction
try:
    from .chinese_gloss_variants import variant_text, gloss_pairs
except ImportError:
    from chinese_gloss_variants import variant_text, gloss_pairs

METHODS = frozenset(('normalized_equal', 'metadata_review', 'gloss_subset_review',
                     'overlap_review', 'restricted_exact', 'notes_equal', 'spelling_review'))
MARGIN = Fraction(1, 5)
OPTIONAL_POS = {
    "nouns which may take the genitive case particle 'no'": 'noun (common) (futsuumeishi)',
    "adverb taking the 'to' particle": 'adverb (fukushi)',
}
EXPRESSION_POS = 'expressions (phrases, clauses, etc.)'
SURU_NOUN_POS = 'noun or participle which takes the aux. verb suru'
COMMON_NOUN_POS = 'noun (common) (futsuumeishi)'
OPTIONAL_MISC = frozenset((
    'word usually written using kana alone', 'onomatopoeic or mimetic word',
    'abbreviation', 'idiomatic expression', 'yojijukugo', 'proverb',
))


def normalize_gloss(text):
    # Preserve case, punctuation, qualifiers and gloss_type. A textual anchor
    # must not collapse US/us, literal/figurative or negated meanings.
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFC', text)).strip()


def normalize_signature(sig):
    glosses = {(kind, value) for kind, text in sig[0] if (value := normalize_gloss(text))}
    return (tuple(sorted(glosses)), *sig[1:])


def normalize_notes(value):
    if value is None:
        return ()
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)) or any(not isinstance(s, str) for s in value):
        return None
    return tuple(sorted({normalize_gloss(s) for s in value if normalize_gloss(s)}))


def source_unrestricted(s):
    known = {'pos', 'glosses', 'field', 'misc', 'notes'}
    return not any(v for k, v in s.items() if k not in known)


def metadata_compatible(source, target):
    """Permit explicit descriptive flags without discarding the shared POS core.

    The caller still requires complete English/type equality. Usage notes,
    dialect, restrictions and competing senses are checked independently.
    """
    if source[2] != target[2]:
        return False
    sp, tp = set(source[1]), set(target[1])
    if not sp or not tp:
        return False
    delta = sp ^ tp
    optional = set(OPTIONAL_POS)
    if EXPRESSION_POS in delta:
        optional.add(EXPRESSION_POS)
    if SURU_NOUN_POS in delta:
        if COMMON_NOUN_POS not in sp & tp:
            return False
        optional.add(SURU_NOUN_POS)
    if not delta <= optional:
        return False
    # A shared exp/vs can itself be the core. Strip these only when they
    # actually differ; globally stripping vs would break existing suru nouns.
    if not sp - optional or sp - optional != tp - optional:
        return False
    if any(OPTIONAL_POS[tag] not in sp & tp for tag in delta & OPTIONAL_POS.keys()):
        return False
    return set(source[3]) ^ set(target[3]) <= OPTIONAL_MISC


def _score(source, target):
    a, b = set(source[0]), set(target[0])
    if not a or not b or not source[1] or not target[1]:
        return None
    if source[1:] != target[1:] and not (a == b and metadata_compatible(source, target)):
        return None
    score = Fraction(len(a & b), len(a | b))
    if source[1:] == target[1:]:
        # Even a non-bijective or partial spelling match is a competitor. It
        # cannot become positive evidence without its own complete proof.
        aa = {(kind, variant_text(text)) for kind, text in a}
        bb = {(kind, variant_text(text)) for kind, text in b}
        score = max(score, Fraction(len(aa & bb), len(aa | bb)))
    return score or None


def _winner(scores):
    if not scores:
        return None
    ordered = sorted(scores, key=lambda pair: (-pair[1], pair[0]))
    if len(ordered) > 1 and ordered[0][1] - ordered[1][1] < MARGIN:
        return None
    return ordered[0][0]


def _evidence_wins(scores, chosen, evidence_score):
    # Ranking may use a spelling-normalized score to discover conflicts.
    # Ordinary overlap/subset output must still win on its raw-text evidence.
    return all(evidence_score - score >= MARGIN for index, score in scores if index != chosen)


def _split_or_merge(i, j, sources, targets):
    # Ignore gloss_type only to detect a conflict, never to create a match.
    a = {text for _, text in sources[i][0]}
    b = {text for _, text in targets[j][2][0]}
    if any((a - b) & {text for _, text in sig[0]}
           for k, (_, _, sig) in enumerate(targets) if k != j):
        return True
    return any((b - a) & {text for _, text in sig[0]}
               for k, sig in enumerate(sources) if k != i)


def _restriction_evidence(context, source_entry, master_pairs):
    restrictions = context.get('restrictions', [])
    if not source_entry or not restrictions:
        return None
    if any(not isinstance(r, dict) or set(r) != {'type', 'value'} or
           r['type'] not in ('stagk', 'stagr') or not isinstance(r['value'], str) or not r['value']
           for r in restrictions):
        return None
    forms = {r['text'] for r in source_entry.get('kanji', [])}
    readings = {r['text'] for r in source_entry.get('kana', [])}
    kanji = {r['value'] for r in restrictions if r['type'] == 'stagk'}
    kana = {r['value'] for r in restrictions if r['type'] == 'stagr'}
    if not kanji <= forms or not kana <= readings:
        return None
    # Exact spelling is intentional: kana aliases cannot manufacture a
    # form/reading combination that neither dictionary actually supports.
    pairs = set()
    for reading in source_entry.get('kana', []):
        text = reading['text']
        pairs.add((text, text))
        if 'word containing no kanji' not in reading.get('info', []):
            pairs.update((f, text) for f in (reading.get('restricted_to') or forms) if f in forms)
    supported = sorted((f, r) for f, r in pairs & set(master_pairs)
                       if (not kanji or f in kanji) and (not kana or r in kana))
    if not supported or not kanji <= {f for f, _ in supported} or not kana <= {r for _, r in supported}:
        return None
    return {'restrictions': restrictions,
            'sourcePairs': [{'form': f, 'reading': r} for f, r in supported]}


def _notes_target(i, normalized, source_notes, targets, contexts):
    """Resolve an exact-signature ambiguity only with complete, unique notes."""
    signature = normalized[i]
    if not signature[0] or not signature[1]:
        return None
    exact_targets = [j for j, (_, _, sig) in enumerate(targets) if sig == signature]
    # Compatible metadata can create a competing source/target even when that
    # competitor emits no proposal. Include it before proving note uniqueness.
    source_group = [k for k, sig in enumerate(normalized) if _score(sig, signature) == 1]
    target_group = [(j, no) for j, (no, _, sig) in enumerate(targets) if _score(signature, sig) == 1]
    if len(exact_targets) < 2 or any(not source_notes[k] for k in source_group):
        return None
    target_notes = {}
    for j, no in target_group:
        context = contexts.get(no, {})
        notes = normalize_notes(context.get('notes'))
        if targets[j][1] or context.get('restrictions') or context.get('dial') or not notes:
            return None
        target_notes[j] = notes
    matches = [j for j, notes in target_notes.items() if notes == source_notes[i]]
    if len(matches) != 1 or matches[0] not in exact_targets or sum(source_notes[k] == source_notes[i] for k in source_group) != 1:
        return None
    return matches[0]


def proposals(sources, master, previous, *, contexts=None, source_entry=None, master_pairs=()):
    """Propose one-to-one, review-only associations inside a verified entry.

    sources: [(raw sense, effective signature)] in source order.
    master: exact signature -> [(master sense number, restricted)].
    previous: source sense -> (status, master sense).
    contexts: master sense -> notes, dialect and exact restrictions.

    Every source and target participates in competition, including occupied,
    restricted and otherwise ineligible records. No sense-order fallback is used.
    """
    contexts = contexts or {}
    normalized = [normalize_signature(sig) for _, sig in sources]
    source_notes = [normalize_notes(raw.get('notes')) for raw, _ in sources]
    targets = sorted((no, restricted, normalize_signature(sig))
                     for sig, rows in master.items() for no, restricted in rows)
    # Keep original multiplicity for the spelling proof. Ranking uses sets,
    # but duplicate/normalization collisions must not disappear from evidence.
    target_glosses = {no: tuple((kind, normalize_gloss(text)) for kind, text in sig[0])
                      for sig, rows in master.items() for no, _ in rows}
    reserved = {no for status, no in previous.values() if status == 'aligned_candidate' and no is not None}
    rows, columns = [[] for _ in sources], [[] for _ in targets]
    for i, signature in enumerate(normalized):
        for j, (_, _, target) in enumerate(targets):
            score = _score(signature, target)
            if score is not None:
                rows[i].append((j, score))
                columns[j].append((i, score))
    forward = [_winner(row) for row in rows]
    reverse = [_winner(column) for column in columns]
    single_sense = sum(bool(sig[0]) for sig in normalized) == 1 and sum(bool(t[2][0]) for t in targets) == 1
    result = {}
    for i, (raw, _) in enumerate(sources):
        status = previous.get(i, ('', None))[0]
        if status not in ('unmatched', 'restricted_review', 'ambiguous') or not source_unrestricted(raw):
            continue
        if source_notes[i] is None:
            continue
        j = _notes_target(i, normalized, source_notes, targets, contexts) if status == 'ambiguous' else forward[i]
        if j is None or (status != 'ambiguous' and reverse[j] != i):
            continue
        no, restricted, target = targets[j]
        context = contexts.get(no, {})
        if no in reserved or context.get('dial') or source_notes[i] != normalize_notes(context.get('notes')):
            continue
        signature = normalized[i]
        a, b = set(signature[0]), set(target[0])
        original_glosses = tuple((kind, normalize_gloss(text)) for kind, text in sources[i][1][0])
        spelling = gloss_pairs(original_glosses, target_glosses[no]) if a != b and signature[1:] == target[1:] else None
        evidence_score = Fraction(1) if spelling else Fraction(len(a & b), len(a | b))
        if status != 'ambiguous' and (not _evidence_wins(rows[i], j, evidence_score) or
                                      not _evidence_wins(columns[j], i, evidence_score)):
            continue
        if _split_or_merge(i, j, normalized, targets):
            continue
        shared = sorted({text for _, text in a & b})
        extra = {}
        if status == 'ambiguous':
            tier = 'notes_equal'
            extra['sharedNotes'] = list(source_notes[i])
        elif restricted:
            if signature != target:
                continue
            extra = _restriction_evidence(context, source_entry, master_pairs)
            if extra is None:
                continue
            tier = 'restricted_exact'
        elif status != 'unmatched' or context.get('restrictions'):
            continue
        elif a == b:
            tier = 'normalized_equal' if signature == target else 'metadata_review'
        elif spelling:
            tier = 'spelling_review'
            extra['glossPairs'] = spelling
        elif len(a & b) * 2 < len(a) or len(a & b) * 2 < len(b):
            continue
        elif a < b:
            if len(a) == 1 and not single_sense:
                continue
            tier = 'gloss_subset_review'
        elif len(shared) >= 2:
            tier = 'overlap_review'
        else:
            continue
        result[i] = {'tier': tier, 'target': no, 'sharedGlosses': shared,
                     'sourceGlosses': sorted({text for _, text in a}),
                     'targetGlosses': sorted({text for _, text in b}), **extra}
    # The notes-only path and ranked path must not contend for the same target.
    uses = {}
    for i, proposal in result.items():
        uses.setdefault(proposal['target'], []).append(i)
    return {i: p for i, p in result.items() if len(uses[p['target']]) == 1}
