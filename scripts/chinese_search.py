"""Public reverse lookup of Chinese definitions, not usage notes or example text.

Every posting is derived from an already allowlisted public entry or sidecar.
Character buckets contain grouped text and compact posting triples; display
pairs are stored once in a separate entry bucket. No private inputs are read.
"""
import json
import sqlite3
import tempfile
import unicodedata
from collections import defaultdict
from contextlib import closing
from itertools import groupby
from pathlib import Path

try:
    from .json_shards import JsonShards
except ImportError:
    from json_shards import JsonShards

SCHEMA = 1
TERMS = 128
ENTRIES = 256
FIELDS = {'chineseSearch': SCHEMA, 'chineseSearchTermBuckets': TERMS,
          'chineseSearchEntryBuckets': ENTRIES}
FILES = frozenset([f'zh-search/terms/{i}.json' for i in range(TERMS)] +
                  [f'zh-search/entries/{i}.json' for i in range(ENTRIES)])
MAX_BYTES = 32 * 1024 * 1024
REVISION_FILE = 'zh-search/revisions.json'
# 0: JMdict Chinese; 1: aligned source; 2: supplemental translation;
# 3: sense-bound learning explanation; 4: unconfirmed entry-level reference.


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def han(ch):
    n = ord(ch)
    return (0x3400 <= n <= 0x4DBF or 0x4E00 <= n <= 0x9FFF or
            0xF900 <= n <= 0xFAFF or 0x20000 <= n <= 0x2FFFF or
            0x30000 <= n <= 0x323AF)


def buckets(text):
    return sorted({ord(c) % TERMS for c in text if han(c)})


def normalized(text):
    return unicodedata.normalize('NFKC', text).strip()


def sidecars(root, revisions):
    """Read only already-published Chinese and learning layers."""
    extra = defaultdict(list)
    for name, kind in (('chinese-supplements.json', 2),
                       ('japanese-learning.json', 3),
                       ('chinese-references.json', 4)):
        path = root / name
        if not path.exists():
            continue
        for row in read(path):
            if kind == 2:
                extra[row['id']].append((row['sense'], kind, row['glosses'], None))
            elif kind == 3:
                extra[row['id']].append((row['sense'], kind, [row['explanationZh']],
                                         {(p['form'], p['reading']) for p in row['pairs']}))
            else:
                for ref in row['references']:
                    if ref.get('reviewStatus') == 'ai_revised_unreviewed':
                        revisions.update((row['id'], 0, normalized(g)) for g in ref['glosses'])
                extra[row['id']].append((0, kind,
                    [g for ref in row['references'] for g in ref['glosses']], None))
    return extra


def projection(entry, additional):
    eid = entry['id']
    pairs = list(dict.fromkeys((p['form'], p['reading']) for p in entry['pairs']))
    # Prefer actual written forms while retaining all valid reading variants.
    # Use the entry's original ordering within the allowed pairs. Alphabetic
    # kana order can surface a secondary reading ahead of the main one.
    forms = {v: i for i, v in enumerate(entry.get('forms', []))}
    readings = {v: i for i, v in enumerate(entry.get('readings', []))}
    pairs.sort(key=lambda p: (p[0] == p[1], forms.get(p[0], len(forms)),
                              readings.get(p[1], len(readings)), p))
    senses = {s['id']: s for s in entry['senses']}
    sources = [(s['id'], 0, [g['text'] for g in s['glosses'] if g['lang'] == 'zho'], None)
               for s in senses.values()]
    sources += [(r['master_sense'], 1, [g['text'] for g in r['glosses']], None)
                for r in entry.get('translations', [])]
    sources += additional
    postings, scopes = set(), {}
    for sense, kind, texts, explicit in sources:
        if kind != 4 and sense not in senses:
            raise ValueError('Chinese search target sense missing')
        restrictions = senses[sense]['restrictions'] if kind != 4 else []
        forms = {r['value'] for r in restrictions if r['type'] == 'stagk'}
        readings = {r['value'] for r in restrictions if r['type'] == 'stagr'}
        allowed = [i for i, pair in enumerate(pairs)
                   if (not forms or pair[0] in forms)
                   and (not readings or pair[1] in readings)
                   and (explicit is None or pair in explicit)]
        if not allowed:
            continue
        for value in texts:
            text = normalized(value)
            if not buckets(text):
                continue
            postings.add((text, eid, sense, kind))
            scopes.setdefault((sense, kind), set()).update(allowed)
    if not postings:
        return None, []
    level = next((r['level'] for r in entry.get('levels', []) if r['level'] in
                  ('N1', 'N2', 'N3', 'N4', 'N5')), '')
    return [eid, level, pairs, [[s, k, sorted(v)] for (s, k), v in sorted(scopes.items())]], sorted(postings)


def write_index(root):
    root = Path(root)
    destination = root / 'zh-search'
    (destination / 'terms').mkdir(parents=True)
    (destination / 'entries').mkdir()
    meta = JsonShards(destination / 'entries', ENTRIES)
    terms = JsonShards(destination / 'terms', TERMS)
    # Keep v1 posting triples and ranking unchanged. The same entry may have
    # several unaligned references, only some of which have been revised.
    revisions = set()
    extra = sidecars(root, revisions)
    # Disk-backed grouping bounds memory even for the complete dictionary.
    with tempfile.TemporaryDirectory(prefix='zh-search-', dir=root.parent) as tmp:
        with closing(sqlite3.connect(str(Path(tmp) / 'terms.sqlite'))) as db:
            db.execute('CREATE TABLE term(text TEXT, id INTEGER, sense INTEGER, kind INTEGER, PRIMARY KEY(text,id,sense,kind)) WITHOUT ROWID')
            for path in sorted((root / 'entries').glob('*.json')):
                batch = []
                for entry in read(path):
                    for tr in entry.get('translations', []):
                        if tr.get('review_status') == 'ai_revised_unreviewed':
                            revisions.update((entry['id'], tr['master_sense'], normalized(g['text']))
                                             for g in tr['glosses'])
                    row, postings = projection(entry, extra.get(entry['id'], []))
                    if row is not None:
                        meta.add(entry['id'] % ENTRIES, row)
                        batch.extend(postings)
                db.executemany('INSERT INTO term VALUES(?,?,?,?)', batch)
            for text, group in groupby(db.execute('SELECT text,id,sense,kind FROM term ORDER BY text,id,sense,kind'), key=lambda r: r[0]):
                row = [text, [r[1:] for r in group]]
                for bucket in buckets(text):
                    terms.add(bucket, row)
    meta.finish()
    terms.finish()
    for rel in FILES:
        path = root / rel
        if not path.exists():
            path.write_text('[]', encoding='utf-8')
        if path.stat().st_size > MAX_BYTES:
            raise ValueError('Chinese search shard exceeds browser size budget')
    if revisions:
        data = json.dumps(sorted(revisions), ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        if len(data) > MAX_BYTES:
            raise ValueError('Chinese revision index exceeds browser size budget')
        (root / REVISION_FILE).write_bytes(data)
        return {**FIELDS, 'chineseSearchRevisions': 1}
    return dict(FIELDS)


def validate_capability(manifest):
    if 'chineseSearchRevisions' in manifest:
        if (type(manifest['chineseSearchRevisions']) is not int or manifest['chineseSearchRevisions'] != 1
                or 'chineseSearch' not in manifest):
            raise ValueError('invalid Chinese revision capability')
    if FIELDS.keys() & manifest.keys():
        if any(type(manifest.get(k)) is not int or manifest[k] != v for k, v in FIELDS.items()):
            raise ValueError('invalid Chinese search capability')
        return True
    return False
