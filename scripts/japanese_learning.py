"""Optional project-authored learning notes bound to unchanged Japanese v1 data.

The registry fixes the parent definition and JMdict target fingerprints before
building. The exporter verifies these pins; it never refreshes them. A valid
record remains AI-assisted and unreviewed, independently of tooling success.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

try:
    from . import japanese_layer as japanese
except ImportError:
    import japanese_layer as japanese


SCHEMA = 1
FILENAME = 'japanese-learning.json'
DATA = Path(__file__).with_name(FILENAME)
MANIFEST_FIELDS = ('japaneseLearning', 'japaneseLearningEntryCount', 'japaneseLearningNoteCount')
FIELDS = frozenset(('id', 'sense', 'definitionKey', 'definitionHash', 'targetHash', 'pairs',
                    'explanationZh', 'usageZh', 'collocations', 'distinctionZh',
                    'exampleTranslations', 'method', 'reviewStatus', 'contentHash'))
# All five community JLPT levels share this optional layer. Keep a finite
# record budget as well as the independent 32 MiB byte budget.
MAX_RECORDS = 10000
MAX_LIST = 1000
MAX_BYTES = 32 * 1024 * 1024
MAX_INTEGER = 2 ** 53 - 1


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                      allow_nan=False).encode('utf-8')


def content_hash(row):
    return hashlib.sha256(canonical({key: value for key, value in row.items()
                                     if key != 'contentHash'})).hexdigest()


def positive(value):
    return type(value) is int and 0 < value <= MAX_INTEGER


def natural(value):
    return type(value) is int and 0 <= value <= MAX_INTEGER


def _read(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= MAX_BYTES,
            'invalid or oversized Japanese learning input file')
    return json.loads(path.read_text(encoding='utf-8'))


def _phrases(rows, *, nonempty):
    require(isinstance(rows, list) and (not nonempty or bool(rows)) and len(rows) <= MAX_LIST
            and all(isinstance(row, dict) and set(row) == {'ja', 'zh'}
                    and japanese.nonempty(row['ja']) and japanese.nonempty(row['zh']) for row in rows),
            'invalid Japanese learning phrase or example translation')


def validate_records(rows):
    """Validate the exact flat contract without changing any input or ordering."""
    require(isinstance(rows, list) and len(rows) <= MAX_RECORDS, 'invalid Japanese learning record array')
    previous = (0, 0)
    for row in rows:
        require(isinstance(row, dict) and set(row) == FIELDS, 'invalid Japanese learning record fields')
        require(positive(row['id']) and positive(row['sense']) and (row['id'], row['sense']) > previous,
                'invalid, duplicate or unordered Japanese learning target')
        previous = (row['id'], row['sense'])
        require(row['definitionKey'] == f'jmdict_ja_supplement:{row["id"]}:{row["sense"]}'
                and all(japanese.fingerprint(row[key]) for key in ('definitionHash', 'targetHash', 'contentHash')),
                'invalid Japanese learning definition identity or fingerprint')
        require(row['method'] == 'ai_assisted' and row['reviewStatus'] == 'unreviewed',
                'Japanese learning v1 records must remain AI-assisted and unreviewed')
        require(all(japanese.nonempty(row[key]) for key in ('explanationZh', 'usageZh', 'distinctionZh')),
                'invalid Japanese learning explanation or usage text')
        require(isinstance(row['pairs'], list) and len(row['pairs']) <= MAX_LIST, 'invalid Japanese learning pairs')
        japanese.pairs(row['pairs'])
        _phrases(row['collocations'], nonempty=True)
        _phrases(row['exampleTranslations'], nonempty=False)
        require(row['contentHash'] == content_hash(row), 'Japanese learning content fingerprint changed')
    return rows


def load(path=None):
    """Read a fixed registry, or return [] when the optional registry is absent."""
    path = Path(path) if path is not None else DATA
    if not path.exists() and not path.is_symlink():
        return []
    return validate_records(_read(path))


def validate_capability(manifest):
    """Require all three fields together and a compatible parent JA capability."""
    if not any(key in manifest for key in MANIFEST_FIELDS):
        return False
    require(all(key in manifest for key in MANIFEST_FIELDS)
            and type(manifest['japaneseLearning']) is int and manifest['japaneseLearning'] == SCHEMA
            and type(manifest.get('japaneseIndex')) is int and manifest['japaneseIndex'] == 1
            and type(manifest.get('japaneseBucketCount')) is int and manifest['japaneseBucketCount'] == 256,
            'invalid Japanese learning capability or parent Japanese layer')
    entries, notes = manifest['japaneseLearningEntryCount'], manifest['japaneseLearningNoteCount']
    require(natural(entries) and natural(notes) and notes <= MAX_RECORDS
            and all(natural(manifest.get(key)) for key in ('entries', 'japaneseEntryCount', 'japaneseSupplementCount'))
            and entries <= min(notes, manifest.get('entries', -1), manifest.get('japaneseEntryCount', -1))
            and notes <= manifest.get('japaneseSupplementCount', -1)
            and (entries > 0 or notes == 0), 'inconsistent Japanese learning counts')
    return True


def _needed_rows(root, directory, modulus, needed):
    found = {}
    for bucket in sorted({identity % modulus for identity in needed}):
        path = root / directory / f'{bucket}.json'
        if not path.exists() and directory == 'entries':
            continue
        rows = _read(path)
        require(isinstance(rows, list), 'Japanese learning dependency bucket is not an array')
        previous = 0
        for row in rows:
            require(isinstance(row, dict) and positive(row.get('id')) and row['id'] > previous
                    and row['id'] % modulus == bucket, 'invalid Japanese learning dependency bucket identity')
            previous = row['id']
            if row['id'] in needed:
                found[row['id']] = row
    return found


def validate_bindings(root, rows):
    """Check actual public dependencies, reading each needed bucket only once."""
    root = Path(root)
    require(root.is_dir() and not root.is_symlink(), 'invalid Japanese learning version directory')
    validate_records(rows)
    if not rows:
        return {'entry': 0, 'note': 0, 'collocation': 0, 'exampleTranslation': 0, 'reviewed': 0}
    needed = {row['id'] for row in rows}
    entries = _needed_rows(root, 'entries', 1024, needed)
    japanese_rows = _needed_rows(root, 'japanese/entries', 256, needed)
    require(needed <= entries.keys() and needed <= japanese_rows.keys(),
            'Japanese learning parent entry or definition is missing')
    credits = japanese.validate_credits(_read(root / japanese.SOURCES))
    require(credits == japanese.CREDIT_IDS, 'Japanese learning requires complete parent source attribution')
    definitions = {}
    for identity, group in japanese_rows.items():
        require(set(group) == {'id', 'definitions'} and isinstance(group['definitions'], list),
                'invalid Japanese learning parent definition group')
        by_key = {}
        previous = ''
        for definition in group['definitions']:
            require(isinstance(definition, dict) and japanese.nonempty(definition.get('key'))
                    and definition['key'] > previous, 'invalid or duplicate Japanese learning parent key')
            previous = definition['key']
            by_key[definition['key']] = definition
        definitions[identity] = by_key
    for row in rows:
        entry = entries[row['id']]
        definition = definitions[row['id']].get(row['definitionKey'])
        require(definition is not None, 'Japanese learning parent definition is missing')
        japanese.validate_definition(definition, entry, credits)
        require(definition['source'] == 'jmdict_ja_supplement' and definition['status'] == 'supplement'
                and definition['method'] == 'ai_assisted' and definition['reviewStatus'] == 'unreviewed',
                'Japanese learning must bind an unreviewed AI-assisted project supplement')
        require(definition['sense'] == row['sense'] and definition['sourceHash'] == row['definitionHash']
                and definition['targetHash'] == row['targetHash'], 'Japanese learning parent or target fingerprint changed')
        sense = next((sense for sense in entry['senses'] if sense['id'] == row['sense']), None)
        require(sense is not None and japanese.source_hash(entry, sense) == row['targetHash'],
                'Japanese learning target context changed')
        actual = {(pair['form'], pair['reading']) for pair in entry['pairs']}
        parent = set(japanese.pairs(definition['pairs']))
        require(set(japanese.pairs(row['pairs'])) <= actual & parent & japanese.sense_pairs(entry, sense),
                'Japanese learning pairs exceed the actual definition or target scope')
        require([example['ja'] for example in row['exampleTranslations']] == definition['examples'],
                'Japanese learning examples must translate every parent example in its original order')
    return {'entry': len(needed), 'note': len(rows),
            'collocation': sum(len(row['collocations']) for row in rows),
            'exampleTranslation': sum(len(row['exampleTranslations']) for row in rows), 'reviewed': 0}


def write_layer(root, *, registry_path=None):
    """Write only a nonempty, validated optional layer; never refresh old pins."""
    root = Path(root)
    destination = root / FILENAME
    require(not destination.exists() and not destination.is_symlink(), 'Japanese learning destination already exists')
    rows = load(registry_path)
    if not rows:
        return {}
    counts = validate_bindings(root, rows)
    raw = canonical(rows) + b'\n'
    require(len(raw) <= MAX_BYTES, 'Japanese learning sidecar exceeds the size limit')
    destination.write_bytes(raw)
    return {'japaneseLearning': SCHEMA, 'japaneseLearningEntryCount': counts['entry'],
            'japaneseLearningNoteCount': counts['note']}


def validate_layer(root, manifest):
    """Validate a public layer after the caller verifies its exact file inventory."""
    root = Path(root)
    if not validate_capability(manifest):
        require(not (root / FILENAME).exists() and not (root / FILENAME).is_symlink(),
                'undeclared Japanese learning sidecar')
        return {'entry': 0, 'note': 0, 'collocation': 0, 'exampleTranslation': 0, 'reviewed': 0}
    counts = validate_bindings(root, _read(root / FILENAME))
    require(counts['entry'] == manifest['japaneseLearningEntryCount']
            and counts['note'] == manifest['japaneseLearningNoteCount'], 'Japanese learning public counts differ')
    return counts
