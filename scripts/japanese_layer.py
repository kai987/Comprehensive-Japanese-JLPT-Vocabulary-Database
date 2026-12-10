"""Japanese source references and explicitly reviewed, fingerprinted sense links.

Source lookup is lexical evidence, not a sense alignment.  An English gloss
intersection only creates an unreviewed candidate.  Authored explanations are
kept separate from dictionary quotations and default to unreviewed.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from contextlib import closing, nullcontext
from datetime import date
from pathlib import Path

SCHEMA = 1
BUCKET_COUNT = 256
INDEX = 'japanese/index.json'
SOURCES = 'japanese/sources.json'
FILES = frozenset((INDEX, SOURCES, *(f'japanese/entries/{i}.json' for i in range(BUCKET_COUNT))))
DATA = Path(__file__).with_name('japanese-supplements.json')
MANIFEST_FIELDS = ('japaneseIndex', 'japaneseBucketCount', 'japaneseEntryCount',
                   'japaneseDefinitionCount', 'japaneseCandidateCount',
                   'japaneseSupplementCount', 'japaneseReviewedCount')
SOURCE_IDS = frozenset(('wordnet', 'verb_handbook', 'jmdict_ja_supplement'))
CREDIT_IDS = SOURCE_IDS | {'wordnet_english'}
CREDIT_FIELDS = frozenset(('id', 'name', 'version', 'url', 'license', 'licenseUrl',
                           'licenseText', 'attribution', 'modifications'))
BASE_FIELDS = frozenset(('key', 'source', 'sourceEntry', 'sourceSense', 'sourceHash',
                         'text', 'examples', 'pairs', 'status', 'method', 'reviewStatus'))
REVIEW_FIELDS = frozenset(('reviewer', 'reviewDate'))
HASH = re.compile(r'[0-9a-f]{64}')
KANA = str.maketrans({code: code - 96 for code in range(0x30A1, 0x30F7)})
SUPPLEMENT_CREDIT = {
    'id': 'jmdict_ja_supplement', 'name': 'Project-authored Japanese explanations',
    'version': '1', 'url': 'https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database',
    'license': 'CC BY-SA 4.0', 'licenseUrl': 'https://creativecommons.org/licenses/by-sa/4.0/',
    'licenseText': 'Project-authored explanations derived from JMdict sense context are distributed under CC BY-SA 4.0. JMdict is copyright EDRDG; attribution and the share-alike terms apply.',
    'attribution': 'JMdict © EDRDG (https://www.edrdg.org/); Japanese wording authored for this project, with method and human-review status recorded separately.',
    'modifications': 'Original Japanese explanations and examples, not quotations from a Japanese monolingual dictionary. AI-assisted records remain unreviewed until an identified human reviews them.',
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def positive(value):
    return type(value) is int and value > 0


def fingerprint(value):
    return isinstance(value, str) and HASH.fullmatch(value) is not None


def norm(value):
    return unicodedata.normalize('NFKC', value.strip()).translate(KANA)


def normalize_gloss(value):
    """Whole gloss equality only: keep punctuation, articles and qualifiers."""
    return ' '.join(unicodedata.normalize('NFKC', value).casefold().split())


def pairs(values, *, empty=False):
    require(isinstance(values, list) and (empty or bool(values)), 'invalid Japanese pairs')
    require(all(isinstance(p, dict) and set(p) == {'form', 'reading'}
                and nonempty(p['form']) and nonempty(p['reading']) for p in values),
            'invalid Japanese pair fields')
    result = [(p['form'], p['reading']) for p in values]
    require(result == sorted(set(result)), 'Japanese pairs must be sorted and unique')
    return result


def pair_objects(values):
    return [{'form': f, 'reading': r} for f, r in sorted(set(values))]


def effective_pos(entry, sense):
    current = []
    for value in entry['senses']:
        if value.get('pos'):
            current = value['pos']
        if value['id'] == sense['id']:
            return list(current)
    raise ValueError('Japanese target sense is missing')


def source_projection(entry, sense):
    """Stable public target context; excludes unrelated translation sidecars."""
    return {
        'id': entry['id'], 'forms': entry['forms'], 'readings': entry['readings'],
        'pairs': [{'form': p['form'], 'reading': p['reading']}
                  for p in sorted(entry['pairs'], key=lambda p: (p['form'], p['reading']))],
        'sense': {
            'id': sense['id'],
            'glosses': [{'lang': g['lang'], 'text': g['text'], 'kind': g.get('kind')}
                        for g in sense['glosses']],
            'pos': effective_pos(entry, sense),
            'restrictions': sense.get('restrictions', []), 'notes': sense.get('notes', []),
        },
    }


def source_hash(entry, sense):
    return digest(source_projection(entry, sense))


def pos_classes(entry, sense):
    result = set()
    for tag in effective_pos(entry, sense):
        tag = tag.strip('&;')
        if tag in {'n', 'n-adv', 'n-t', 'n-pref', 'n-suf', 'n-pr'}:
            result.add('n')
        if tag.startswith(('v1', 'v2', 'v4', 'v5')) or tag in {'vk', 'vn', 'vr', 'vs', 'vs-c', 'vs-i', 'vs-s', 'vz'}:
            result.add('v')
        if tag.startswith('adj-'):
            result.add('a')
        if tag in {'adv', 'adv-to'}:
            result.add('r')
    return result


def sense_pairs(entry, sense):
    restrictions = sense.get('restrictions', [])
    require(isinstance(restrictions, list) and all(isinstance(r, dict)
            and set(r) == {'type', 'value'} and r['type'] in {'stagk', 'stagr'}
            and nonempty(r['value']) for r in restrictions), 'invalid Japanese target restrictions')
    forms = {r['value'] for r in restrictions if r['type'] == 'stagk'}
    readings = {r['value'] for r in restrictions if r['type'] == 'stagr'}
    # Restrictions use the actual stored spellings, not normalized aliases.
    return {(p['form'], p['reading']) for p in entry['pairs']
            if (not forms or p['form'] in forms) and (not readings or p['reading'] in readings)}


def english_glosses(sense):
    return {normalize_gloss(g['text']) for g in sense.get('glosses', [])
            if g.get('lang') == 'eng' and nonempty(g.get('text'))}


def review_evidence(row):
    reviewed = row.get('reviewStatus') == 'reviewed'
    require((REVIEW_FIELDS <= row.keys()) if reviewed else not (REVIEW_FIELDS & row.keys()),
            'Japanese reviewed records need reviewer and reviewDate; unreviewed records must omit them')
    if reviewed:
        require(nonempty(row['reviewer']) and isinstance(row['reviewDate'], str), 'invalid Japanese reviewer')
        try:
            valid = date.fromisoformat(row['reviewDate']).isoformat() == row['reviewDate']
        except ValueError:
            valid = False
        require(valid, 'invalid Japanese human review date')


def load_editorial(path=DATA):
    """Read original supplements or explicit human alignment overrides.

    A supplement contains id/sense/targetHash/text, optional examples, method
    and reviewStatus.  An alignment override contains id/key/sourceHash/sense/
    targetHash and human review evidence.  Neither can silently follow a changed
    JMdict sense or changed dictionary source record.
    """
    return validate_editorial(json.loads(Path(path).read_text(encoding='utf-8')))


def validate_editorial(rows):
    """Normalize conservative defaults, then validate an editorial input array."""
    require(isinstance(rows, list), 'Japanese editorial input must be an array')
    result, seen = [], set()
    for original in rows:
        require(isinstance(original, dict), 'invalid Japanese editorial record')
        row = dict(original)
        alignment = 'key' in row
        required = {'id', 'sense', 'targetHash'} | ({'key', 'sourceHash'} if alignment else {'text'})
        allowed = required | {'method', 'reviewStatus'} | REVIEW_FIELDS | (set() if alignment else {'examples'})
        require(required <= row.keys() <= allowed, 'invalid Japanese editorial fields')
        row.setdefault('method', 'human' if alignment else 'ai_assisted')
        row.setdefault('reviewStatus', 'unreviewed')
        require(positive(row['id']) and positive(row['sense']) and fingerprint(row['targetHash']),
                'invalid Japanese editorial target')
        require(row['reviewStatus'] in {'unreviewed', 'reviewed'}, 'invalid Japanese editorial review status')
        if alignment:
            require(nonempty(row['key']) and fingerprint(row['sourceHash'])
                    and row['method'] == 'human' and row['reviewStatus'] == 'reviewed',
                    'Japanese source alignment requires human review')
            identity = (row['id'], row['key'])
        else:
            row.setdefault('examples', [])
            require(nonempty(row['text']) and isinstance(row['examples'], list)
                    and all(nonempty(t) for t in row['examples'])
                    and row['method'] in {'ai_assisted', 'human'}, 'invalid Japanese supplement text or method')
            identity = (row['id'], f'jmdict_ja_supplement:{row["id"]}:{row["sense"]}')
        require(identity not in seen, 'duplicate Japanese editorial record')
        review_evidence(row)
        seen.add(identity)
        result.append(row)
    return result


def supplement_source(row):
    return {'source': 'jmdict_ja_supplement', 'sourceEntry': str(row['id']),
            'sourceSense': str(row['sense']), 'targetHash': row['targetHash'],
            'text': row['text'], 'examples': row['examples'], 'method': row['method']}


def _source_records(records):
    fields = {'source', 'sourceEntry', 'sourceSense', 'sourceHash', 'text', 'examples',
              'pairs', 'pos', 'englishGlosses', 'englishDefinitions'}
    keys, index = set(), defaultdict(list)
    for i, row in enumerate(records):
        require(isinstance(row, dict) and set(row) == fields, 'invalid Japanese source record fields')
        require(row['source'] in {'wordnet', 'verb_handbook'}
                and all(nonempty(row[k]) for k in ('sourceEntry', 'sourceSense', 'text')),
                'invalid Japanese source identity')
        require(fingerprint(row['sourceHash']) and row['sourceHash'] == digest({k: v for k, v in row.items() if k != 'sourceHash'}),
                'Japanese source fingerprint mismatch')
        for field in ('examples', 'englishGlosses', 'englishDefinitions'):
            require(isinstance(row[field], list) and all(nonempty(t) for t in row[field]), 'invalid Japanese source text list')
        require(isinstance(row['pos'], list) and bool(row['pos']) and len(set(row['pos'])) == len(row['pos'])
                and set(row['pos']) <= {'n', 'v', 'a', 'r'}, 'invalid Japanese source POS')
        key = f'{row["source"]}:{row["sourceEntry"]}:{row["sourceSense"]}'
        require(key not in keys, 'duplicate Japanese source identity')
        keys.add(key)
        for pair in sorted({(norm(f), norm(r)) for f, r in pairs(row['pairs'], empty=True)}):
            index[pair].append(i)
    return index


class _MatchingContext:
    """Reuse derived target values for one unchanged entry during production.

    Scope construction remains eager inside matching, including entries with no
    source hits. English and fingerprint dictionaries exist only if requested.
    Sense object identities keep distinct records distinct even when callers
    supply duplicate numeric IDs. No context survives a ``write_layer`` entry.
    """

    __slots__ = ('entry', '_scopes', '_english', '_hashes')

    def __init__(self, entry):
        self.entry = entry
        self._scopes = None
        self._english = None
        self._hashes = None

    def scopes(self):
        if self._scopes is None:
            self._scopes = [(s, sense_pairs(self.entry, s), pos_classes(self.entry, s))
                            for s in self.entry['senses']]
        return self._scopes

    def allowed(self, sense):
        return next(allowed for value, allowed, _ in self.scopes() if value is sense)

    def positions(self, sense):
        return next(pos for value, _, pos in self.scopes() if value is sense)

    def english(self, sense):
        if self._english is None:
            self._english = {}
        key = id(sense)
        if key not in self._english:
            self._english[key] = english_glosses(sense)
        return self._english[key]

    def target_hash(self, sense):
        if self._hashes is None:
            self._hashes = {}
        key = id(sense)
        if key not in self._hashes:
            self._hashes[key] = source_hash(self.entry, sense)
        return self._hashes[key]


def match_entry(entry, records, index, *, _context=None):
    """Return source references; candidate placement never changes review status."""
    if _context is not None:
        require(_context.entry is entry, 'Japanese matching context belongs to another entry')
    matched = defaultdict(set)
    for p in entry['pairs']:
        for i in index.get((norm(p['form']), norm(p['reading'])), ()):
            matched[i].add((p['form'], p['reading']))
    definitions = []
    context = _context if _context is not None else _MatchingContext(entry)
    contexts = context.scopes()
    for i, actual in matched.items():
        source = records[i]
        source_pos = set(source['pos']) if contexts else set()
        eligible = [(s, allowed) for s, allowed, pos in contexts
                    if pos & source_pos and actual & allowed]
        scoped = set().union(*(actual & allowed for _, allowed in eligible)) if eligible else set()
        if not scoped:
            continue
        row = {k: source[k] for k in ('source', 'sourceEntry', 'sourceSense', 'sourceHash', 'text', 'examples')}
        row.update(key=f'{source["source"]}:{source["sourceEntry"]}:{source["sourceSense"]}',
                   pairs=pair_objects(scoped), status='reference', method='exact_pair_pos', reviewStatus='unreviewed')
        # Full gloss strings are evidence.  English definitions are retained in
        # the source cache, but never tokenized into artificial matching glosses.
        source_english = {normalize_gloss(t) for t in source['englishGlosses'] if nonempty(t)}
        candidates = []
        for sense, allowed in eligible:
            shared = sorted(source_english & context.english(sense))
            if shared and scoped <= allowed:
                candidates.append({'sense': sense['id'], 'sharedGlosses': shared,
                                   'targetHash': context.target_hash(sense)})
        if candidates:
            row.update(status='candidate', method='english_gloss_overlap',
                       candidates=sorted(candidates, key=lambda c: c['sense']))
        definitions.append(row)
    return sorted(definitions, key=lambda r: r['key'])


def apply_editorial(entry, definitions, editorial, source_pos=None, *, _context=None):
    if _context is not None:
        require(_context.entry is entry, 'Japanese matching context belongs to another entry')
    result = {row['key']: row for row in definitions}
    senses = {s['id']: s for s in entry['senses']}
    for edit in editorial:
        sense = senses.get(edit['sense'])
        target_hash = None
        if sense is not None:
            target_hash = _context.target_hash(sense) if _context is not None else source_hash(entry, sense)
        require(sense is not None and target_hash == edit['targetHash'],
                f'Japanese editorial target changed: {entry["id"]}/{edit["sense"]}')
        allowed = _context.allowed(sense) if _context is not None else sense_pairs(entry, sense)
        require(bool(allowed), 'Japanese editorial target has no permitted pair')
        if 'key' in edit:
            original = result.get(edit['key'])
            require(original is not None and original['sourceHash'] == edit['sourceHash'],
                    'Japanese reviewed source changed or no longer matches')
            require(set(pairs(original['pairs'])) <= allowed,
                    'Japanese reviewed source pairs violate target restrictions')
            if source_pos is not None:
                positions = _context.positions(sense) if _context is not None else pos_classes(entry, sense)
                require(positions & source_pos[edit['key']],
                        'Japanese reviewed source POS is incompatible with target')
            row = {k: v for k, v in original.items() if k != 'candidates'}
            row.update(status='reviewed', method='human', sense=edit['sense'], targetHash=edit['targetHash'])
        else:
            source = supplement_source(edit)
            key = f'jmdict_ja_supplement:{entry["id"]}:{edit["sense"]}'
            row = {k: source[k] for k in ('source', 'sourceEntry', 'sourceSense', 'text', 'examples')}
            row.update(key=key, sourceHash=digest(source), pairs=pair_objects(allowed),
                       status='supplement', sense=edit['sense'], targetHash=edit['targetHash'], method=edit['method'])
        row['reviewStatus'] = edit['reviewStatus']
        for field in REVIEW_FIELDS:
            if field in edit:
                row[field] = edit[field]
        result[row['key']] = row
    return sorted(result.values(), key=lambda r: r['key'])


def _write_json(path, value):
    Path(path).write_bytes(json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8'))


def validate_credits(rows):
    require(isinstance(rows, list) and bool(rows), 'Japanese source credits must be an array')
    seen = set()
    for row in rows:
        require(isinstance(row, dict) and set(row) == CREDIT_FIELDS
                and all(nonempty(v) for v in row.values()), 'invalid Japanese source credit')
        require(row['id'] in CREDIT_IDS and row['id'] not in seen, 'invalid or duplicate Japanese credit ID')
        for field in ('url', 'licenseUrl'):
            require(row[field].startswith('https://'), 'invalid Japanese credit URL')
        seen.add(row['id'])
    return seen


def write_layer(master_sqlite, root, source_dir, *, editorial_path=DATA):
    """Write the complete version-directory sidecar and return manifest extras.

    This function only reads local, pinned source archives; load_sources never
    downloads.  The caller includes FILES in its inventory and integrity seal.
    """
    if __package__:
        from .japanese_sources import load_sources
        from .catalog_common import base_entries, EXPORT_BATCH_ENTRIES
    else:
        from japanese_sources import load_sources
        from catalog_common import base_entries, EXPORT_BATCH_ENTRIES
    records, credits = load_sources(source_dir)
    index = _source_records(records)
    source_pos = {f'{r["source"]}:{r["sourceEntry"]}:{r["sourceSense"]}': set(r['pos']) for r in records}
    credits = [*credits, dict(SUPPLEMENT_CREDIT)]
    credit_ids = validate_credits(credits)
    require(credit_ids == CREDIT_IDS, 'incomplete Japanese source attribution')
    require(all(r['source'] in credit_ids for r in records), 'missing Japanese source credit')
    editorial = defaultdict(list)
    for row in load_editorial(editorial_path):
        editorial[row['id']].append(row)
    pending = set(editorial)
    buckets = [[] for _ in range(BUCKET_COUNT)]
    counts = Counter(entry=0, definition=0, candidate=0, supplement=0, reviewed=0)
    connection = (nullcontext(master_sqlite) if isinstance(master_sqlite, sqlite3.Connection)
                  else closing(sqlite3.connect(Path(master_sqlite).resolve().as_uri() + '?mode=ro', uri=True)))
    with connection as db:
        cursor = db.execute('SELECT ent_seq FROM entries ORDER BY ent_seq')
        while batch := cursor.fetchmany(EXPORT_BATCH_ENTRIES):
            for entry in base_entries(db, [r[0] for r in batch]):
                context = _MatchingContext(entry)
                definitions = match_entry(entry, records, index, _context=context)
                if entry['id'] in editorial:
                    definitions = apply_editorial(entry, definitions, editorial[entry['id']], source_pos,
                                                  _context=context)
                    pending.remove(entry['id'])
                if not definitions:
                    continue
                buckets[entry['id'] % BUCKET_COUNT].append({'id': entry['id'], 'definitions': definitions})
                counts['entry'] += 1
                counts['definition'] += len(definitions)
                counts['candidate'] += sum(r['status'] == 'candidate' for r in definitions)
                counts['supplement'] += sum(r['status'] == 'supplement' for r in definitions)
                counts['reviewed'] += sum(r['reviewStatus'] == 'reviewed' for r in definitions)
    require(not pending, 'Japanese editorial entries are missing from master')
    root = Path(root)
    dest = root / 'japanese'
    require(not dest.exists(), 'Japanese layer destination already exists')
    (dest / 'entries').mkdir(parents=True)
    index_rows = []
    for i, rows in enumerate(buckets):
        _write_json(dest / 'entries' / f'{i}.json', rows)
        index_rows.append([i, len(rows), sum(len(r['definitions']) for r in rows)])
    _write_json(root / INDEX, index_rows)
    _write_json(root / SOURCES, sorted(credits, key=lambda r: r['id']))
    return {'japaneseIndex': SCHEMA, 'japaneseBucketCount': BUCKET_COUNT,
            'japaneseEntryCount': counts['entry'], 'japaneseDefinitionCount': counts['definition'],
            'japaneseCandidateCount': counts['candidate'], 'japaneseSupplementCount': counts['supplement'],
            'japaneseReviewedCount': counts['reviewed']}


class _DefinitionContext:
    """Reuse one immutable entry's scope only within a validation call.

    Every new layer pass constructs fresh contexts. Nothing is cached by entry
    ID or filename, so changed source data cannot reuse a previous validation.
    """

    def __init__(self, entry):
        self.entry = entry
        self.known_pairs = {(p['form'], p['reading']) for p in entry['pairs']}
        self.senses = {sense['id']: sense for sense in entry['senses']}
        self.allowed_pairs = {}
        self.any_sense_pairs = set()
        for sense in entry['senses']:
            allowed = sense_pairs(entry, sense)
            self.allowed_pairs[sense['id']] = allowed
            self.any_sense_pairs.update(allowed)
        self.hashes = {}
        self.glosses = {}

    def target_hash(self, number):
        if number not in self.hashes:
            self.hashes[number] = source_hash(self.entry, self.senses[number])
        return self.hashes[number]

    def english(self, number):
        if number not in self.glosses:
            self.glosses[number] = english_glosses(self.senses[number])
        return self.glosses[number]


def validate_definition(row, entry, credit_ids=SOURCE_IDS):
    return _validate_definition(row, entry, credit_ids)


def _validate_definition(row, entry, credit_ids, context=None):
    require(isinstance(row, dict) and BASE_FIELDS <= row.keys(), 'missing Japanese definition fields')
    status, review = row['status'], row['reviewStatus']
    require(status in {'reference', 'candidate', 'supplement', 'reviewed'}
            and review in {'unreviewed', 'reviewed'}, 'invalid Japanese definition status')
    extra = {'candidates'} if status == 'candidate' else {'sense', 'targetHash'} if status in {'supplement', 'reviewed'} else set()
    if review == 'reviewed':
        extra |= REVIEW_FIELDS
    require(set(row) == BASE_FIELDS | extra, 'unexpected Japanese definition fields')
    require(row['source'] in SOURCE_IDS and row['source'] in credit_ids
            and all(nonempty(row[k]) for k in ('sourceEntry', 'sourceSense', 'text'))
            and fingerprint(row['sourceHash']), 'invalid Japanese definition provenance')
    require(row['key'] == f'{row["source"]}:{row["sourceEntry"]}:{row["sourceSense"]}',
            'invalid Japanese definition key')
    require(isinstance(row['examples'], list) and all(nonempty(t) for t in row['examples']), 'invalid Japanese examples')
    actual = set(pairs(row['pairs']))
    if context is not None:
        require(context.entry is entry, 'Japanese validation context belongs to another entry')
    known = context.known_pairs if context is not None else {(p['form'], p['reading']) for p in entry['pairs']}
    require(actual <= known, 'Japanese definition pair is not an actual master pair')
    if context is None:
        context = _DefinitionContext(entry)
    senses = context.senses
    require(actual <= context.any_sense_pairs,
            'Japanese source pairs excluded by every target sense')
    review_evidence(row)
    if status in {'reference', 'candidate'}:
        require(row['source'] != 'jmdict_ja_supplement' and review == 'unreviewed'
                and row['method'] == ('exact_pair_pos' if status == 'reference' else 'english_gloss_overlap'),
                'Japanese references cannot claim reviewed sense alignment')
    else:
        no = row['sense']
        require(positive(no) and no in senses and fingerprint(row['targetHash'])
                and row['targetHash'] == context.target_hash(no), 'Japanese target fingerprint changed or sense missing')
        require(actual <= context.allowed_pairs[no], 'Japanese target pair violates restrictions')
        if status == 'supplement':
            require(row['source'] == 'jmdict_ja_supplement' and row['method'] in {'ai_assisted', 'human'}
                    and row['sourceEntry'] == str(entry['id']) and row['sourceSense'] == str(no), 'invalid Japanese supplement provenance')
            expected = supplement_source({'id': entry['id'], **row})
            require(row['sourceHash'] == digest(expected), 'Japanese supplement fingerprint changed')
        else:
            require(row['source'] != 'jmdict_ja_supplement' and row['method'] == 'human' and review == 'reviewed',
                    'Japanese source alignment requires human review')
    if status == 'candidate':
        candidates = row['candidates']
        require(isinstance(candidates, list) and bool(candidates), 'Japanese candidates must be nonempty')
        previous = 0
        for candidate in candidates:
            require(isinstance(candidate, dict) and set(candidate) == {'sense', 'sharedGlosses', 'targetHash'},
                    'invalid Japanese candidate fields')
            no, shared = candidate['sense'], candidate['sharedGlosses']
            require(positive(no) and no > previous and no in senses, 'invalid or duplicate Japanese candidate target')
            require(isinstance(shared, list) and bool(shared) and all(nonempty(t) and normalize_gloss(t) == t for t in shared)
                    and shared == sorted(set(shared)) and set(shared) <= context.english(no),
                    'invalid Japanese whole-gloss evidence')
            require(fingerprint(candidate['targetHash']) and candidate['targetHash'] == context.target_hash(no),
                    'Japanese candidate target fingerprint changed')
            require(actual <= context.allowed_pairs[no], 'Japanese candidate pairs violate restrictions')
            previous = no


def validate_layer(root, manifest, entries=None):
    """Validate a version directory after its caller verifies file inventory.

    Optional entries is an id->complete public-entry mapping.  Otherwise each
    Japanese bucket reads its four corresponding core buckets once.  A source
    record hash authenticates cached evidence during building; independently
    authenticating that source requires the pinned raw archives, not just this
    public sidecar.  Target hashes and scopes are fully rechecked here.
    """
    root = Path(root)
    require(all(k in manifest for k in MANIFEST_FIELDS), 'incomplete Japanese manifest capability')
    require(type(manifest['japaneseIndex']) is int and manifest['japaneseIndex'] == SCHEMA
            and type(manifest['japaneseBucketCount']) is int and manifest['japaneseBucketCount'] == BUCKET_COUNT,
            'invalid Japanese manifest capability')
    require(all(type(manifest[k]) is int and manifest[k] >= 0 for k in MANIFEST_FIELDS[2:]), 'invalid Japanese manifest count')
    credit_ids = validate_credits(json.loads((root / SOURCES).read_text(encoding='utf-8')))
    require(credit_ids == CREDIT_IDS, 'incomplete Japanese source attribution')
    rows = json.loads((root / INDEX).read_text(encoding='utf-8'))
    require(isinstance(rows, list) and len(rows) == BUCKET_COUNT, 'invalid Japanese index')
    counts = Counter(entry=0, definition=0, candidate=0, supplement=0, reviewed=0)
    for bucket, expected in enumerate(rows):
        require(isinstance(expected, list) and len(expected) == 3 and all(type(n) is int and n >= 0 for n in expected)
                and expected[0] == bucket, 'invalid Japanese bucket index row')
        payload = json.loads((root / 'japanese/entries' / f'{bucket}.json').read_text(encoding='utf-8'))
        require(isinstance(payload, list), 'Japanese entry bucket must be an array')
        targets = entries
        if targets is None:
            targets = {}
            for core_bucket in range(bucket, 1024, BUCKET_COUNT):
                path = root / 'entries' / f'{core_bucket}.json'
                if path.is_file():
                    for entry in json.loads(path.read_text(encoding='utf-8')):
                        require(positive(entry.get('id')) and entry['id'] % 1024 == core_bucket
                                and entry['id'] not in targets, 'invalid Japanese core target bucket')
                        targets[entry['id']] = entry
        last, definitions = 0, 0
        for record in payload:
            require(isinstance(record, dict) and set(record) == {'id', 'definitions'}, 'invalid Japanese entry fields')
            eid, values = record['id'], record['definitions']
            require(positive(eid) and eid > last and eid % BUCKET_COUNT == bucket and eid in targets,
                    'Japanese entry target missing, unsorted or in wrong bucket')
            require(isinstance(values, list) and bool(values), 'Japanese definitions must be nonempty')
            context = _DefinitionContext(targets[eid])
            previous = ''
            for value in values:
                _validate_definition(value, targets[eid], credit_ids, context)
                require(value['key'] > previous, 'duplicate or unsorted Japanese definition key')
                previous = value['key']
                counts['candidate'] += value['status'] == 'candidate'
                counts['supplement'] += value['status'] == 'supplement'
                counts['reviewed'] += value['reviewStatus'] == 'reviewed'
            last = eid
            definitions += len(values)
        require(expected == [bucket, len(payload), definitions], 'Japanese bucket counts mismatch')
        counts['entry'] += len(payload)
        counts['definition'] += definitions
    for key in ('entry', 'definition', 'candidate', 'supplement', 'reviewed'):
        require(manifest['japanese' + key.title() + 'Count'] == counts[key], 'Japanese manifest counts mismatch')
    return dict(counts)
