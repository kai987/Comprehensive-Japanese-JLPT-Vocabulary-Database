"""Source-bound corrections to existing Tomoshi Chinese translations.

The original entry and its source review status remain untouched.  Revisions are
published separately only when the complete original sense and translation match.
"""
from collections import Counter, defaultdict
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from urllib.parse import urlsplit

FILENAME = 'chinese-revisions.json'
DATA = Path(__file__).with_name(FILENAME)
INPUT_FIELDS = {'id', 'source', 'glosses', 'reason', 'evidence', 'method', 'reviewStatus'}
OUTPUT_FIELDS = {'id', 'sense', 'sourceId', 'sourceSense', 'sourceHash',
                 'originalGlosses', 'glosses', 'source', 'method', 'reviewStatus',
                 'reason', 'evidence'}
SENSE_FIELDS = {'id', 'glosses', 'pos', 'restrictions', 'notes'}
TRANSLATION_FIELDS = {'master_sense', 'source_id', 'source_sense', 'glosses', 'review_status'}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def source_of(entry, sense, translation):
    return {'forms': entry['forms'], 'readings': entry['readings'],
            'sense': sense, 'translation': translation}


def source_hash(eid, source):
    return hashlib.sha256(canonical({'id': eid, 'source': source})).hexdigest()


def positive(value):
    return type(value) is int and value > 0


def nonnegative(value):
    return type(value) is int and value >= 0


def text(value):
    return isinstance(value, str) and bool(value.strip())


def texts(value, *, empty=False, unique=False):
    return (isinstance(value, list) and (empty or bool(value))
            and all(text(v) for v in value)
            and (not unique or len(value) == len(set(value))))


def fields(value, expected):
    return isinstance(value, dict) and set(value) == expected


def evidence_urls(value):
    if not texts(value, unique=True):
        return False
    for url in value:
        if any(c.isspace() or ord(c) < 32 for c in url):
            return False
        try:
            parsed = urlsplit(url)
            if (parsed.scheme not in ('http', 'https') or not parsed.hostname
                    or parsed.username is not None or parsed.password is not None):
                return False
            parsed.port  # Invalid ports also make an evidence URL invalid.
        except ValueError:
            return False
    return True


def _provenance(row):
    # An AI pass is not independent human review, including corrections to an
    # earlier AI/source translation.  Do not promote either review status here.
    if (row['method'] != 'ai_assisted' or row['reviewStatus'] != 'unreviewed'
            or not text(row['reason']) or not evidence_urls(row['evidence'])
            or not texts(row['glosses'], unique=True)):
        raise ValueError('invalid revision translation or provenance')


def _source(eid, src):
    if not positive(eid) or not fields(src, {'forms', 'readings', 'sense', 'translation'}):
        raise ValueError('invalid revision source')
    if not texts(src['forms'], empty=True) or not texts(src['readings']):
        raise ValueError('invalid revision identity')
    sense, translation = src['sense'], src['translation']
    if not fields(sense, SENSE_FIELDS) or not positive(sense['id']):
        raise ValueError('invalid revision source sense')
    if (not isinstance(sense['glosses'], list)
            or not all(fields(g, {'lang', 'text', 'kind'})
                       and text(g['lang']) and isinstance(g['text'], str)
                       and (g['kind'] is None or isinstance(g['kind'], str))
                       for g in sense['glosses'])
            or not texts(sense['pos'], empty=True)
            or not texts(sense['notes'], empty=True)
            or not isinstance(sense['restrictions'], list)
            or not all(fields(r, {'type', 'value'}) and text(r['type']) and text(r['value'])
                       for r in sense['restrictions'])):
        raise ValueError('invalid revision source sense metadata')
    if (not fields(translation, TRANSLATION_FIELDS)
            or not positive(translation['master_sense'])
            or translation['master_sense'] != sense['id']
            or translation['source_id'] != str(eid)
            or not isinstance(translation['source_id'], str)
            or not nonnegative(translation['source_sense'])
            or not text(translation['review_status'])
            or not isinstance(translation['glosses'], list)
            or not translation['glosses']
            or not all(fields(g, {'text'}) and text(g['text'])
                       for g in translation['glosses'])):
        raise ValueError('invalid revision original translation')
    return eid, sense['id'], translation['source_sense']


def _input(row):
    if not fields(row, INPUT_FIELDS):
        raise ValueError('invalid revision input fields')
    key = _source(row['id'], row['source'])
    _provenance(row)
    return key


def _no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate revision JSON object key')
        result[key] = value
    return result


def load(path=DATA):
    rows = json.loads(Path(path).read_text(encoding='utf-8'),
                      object_pairs_hook=_no_duplicate_keys)
    if not isinstance(rows, list):
        raise ValueError('revision input must be an array')
    result = {}
    for row in rows:
        key = _input(row)
        if key in result:
            raise ValueError('duplicate revision target')
        result[key] = row
    return result


def _current_source(entry, sense_id, source_sense):
    """Return one unambiguous full source, never guess from gloss similarity."""
    if not isinstance(entry, dict) or not positive(entry.get('id')):
        return None
    senses, translations = entry.get('senses'), entry.get('translations')
    if not isinstance(senses, list) or not isinstance(translations, list):
        return None
    selected_senses = [s for s in senses if isinstance(s, dict)
                       and type(s.get('id')) is int and s['id'] == sense_id]
    selected_translations = [t for t in translations if isinstance(t, dict)
                             and type(t.get('master_sense')) is int
                             and t['master_sense'] == sense_id
                             and t.get('source_id') == str(entry['id'])
                             and type(t.get('source_sense')) is int
                             and t['source_sense'] == source_sense]
    if len(selected_senses) != 1 or len(selected_translations) != 1:
        return None
    try:
        src = source_of(entry, selected_senses[0], selected_translations[0])
        _source(entry['id'], src)
    except (KeyError, ValueError):
        return None
    return src


class Revisions:
    def __init__(self, records):
        if not isinstance(records, dict):
            raise ValueError('revision records must be keyed by (id, sense, sourceSense)')
        self.records = defaultdict(list)
        for key, row in records.items():
            actual = _input(row)
            if (type(key) is not tuple or len(key) != 3
                    or any(type(v) is not int for v in key) or key != actual):
                raise ValueError('revision input key does not match source')
            self.records[key[0]].append((key, deepcopy(row)))
        for rows in self.records.values():
            rows.sort(key=lambda item: item[0])
        self.published = []
        self.skipped = Counter()
        self.seen = set()

    def match(self, entry):
        eid = entry.get('id') if isinstance(entry, dict) else None
        if not positive(eid) or eid not in self.records:
            return
        for key, row in self.records[eid]:
            if key in self.seen:
                raise ValueError('duplicate catalog entry for revision target')
            self.seen.add(key)
            _, sense_id, source_sense = key
            src = _current_source(entry, sense_id, source_sense)
            if src is None or canonical(src) != canonical(row['source']):
                self.skipped['source_changed'] += 1
                continue
            self.published.append({
                'id': eid, 'sense': sense_id, 'sourceId': str(eid),
                'sourceSense': source_sense, 'sourceHash': source_hash(eid, src),
                'originalGlosses': [g['text'] for g in src['translation']['glosses']],
                'glosses': list(row['glosses']), 'source': 'Tomoshi',
                'method': row['method'], 'reviewStatus': row['reviewStatus'],
                'reason': row['reason'], 'evidence': list(row['evidence'])
            })

    def finish(self):
        self.skipped['entry_missing'] = sum(key not in self.seen
                                           for rows in self.records.values() for key, _ in rows)
        return deepcopy(sorted(self.published,
                               key=lambda row: (row['id'], row['sense'], row['sourceSense'])))


def _output(row):
    if not fields(row, OUTPUT_FIELDS):
        raise ValueError('invalid revision sidecar fields')
    eid, sense_id, source_sense = row['id'], row['sense'], row['sourceSense']
    if (not positive(eid) or not positive(sense_id) or not nonnegative(source_sense)
            or not isinstance(row['sourceId'], str) or row['sourceId'] != str(eid)):
        raise ValueError('invalid revision sidecar identity')
    h = row['sourceHash']
    if not isinstance(h, str) or len(h) != 64 or any(c not in '0123456789abcdef' for c in h):
        raise ValueError('invalid revision source fingerprint')
    if row['source'] != 'Tomoshi' or not texts(row['originalGlosses']):
        raise ValueError('invalid revision original Chinese provenance')
    _provenance(row)
    return eid, sense_id, source_sense


def validate(rows):
    if not isinstance(rows, list):
        raise ValueError('Chinese revisions must be an array')
    groups = defaultdict(dict)
    last = None
    for row in rows:
        key = _output(row)
        if last is not None and key <= last:
            raise ValueError('unsorted or duplicate revision target')
        last = key
        eid, sense_id, source_sense = key
        groups[eid][(sense_id, source_sense)] = row
    return dict(groups)


def validate_entry(entry, revisions):
    if not isinstance(entry, dict) or not positive(entry.get('id')) or not isinstance(revisions, dict):
        raise ValueError('invalid revision target entry or group')
    for key, row in revisions.items():
        eid, sense_id, source_sense = _output(row)
        if (type(key) is not tuple or len(key) != 2
                or any(type(v) is not int for v in key)
                or key != (sense_id, source_sense) or eid != entry['id']):
            raise ValueError('revision target group does not match source')
        src = _current_source(entry, sense_id, source_sense)
        if (src is None or [g['text'] for g in src['translation']['glosses']] != row['originalGlosses']
                or source_hash(eid, src) != row['sourceHash']):
            raise ValueError('revision target changed, missing, duplicated or malformed')
