"""Independent reconstruction of reverse-search shards from published source rows.

Do not import or execute the index writer. Reconstruct the complete expected
byte stream using a disk-backed ordered relation, including scope and provenance.
"""
import hashlib
import json
import sqlite3
import tempfile
import unicodedata
from collections import defaultdict
from contextlib import closing
from itertools import groupby
from pathlib import Path

TERM_COUNT = 128
ENTRY_COUNT = 256
FIELDS = {'chineseSearch': 1, 'chineseSearchTermBuckets': TERM_COUNT,
          'chineseSearchEntryBuckets': ENTRY_COUNT}
FILES = {f'zh-search/terms/{n}.json' for n in range(TERM_COUNT)} | {
         f'zh-search/entries/{n}.json' for n in range(ENTRY_COUNT)}


def read(p):
    return json.loads(p.read_text(encoding='utf-8'))


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def term_buckets(text):
    return {ord(ch) % TERM_COUNT for ch in text if
            0x3400 <= ord(ch) <= 0x4DBF or 0x4E00 <= ord(ch) <= 0x9FFF or
            0xF900 <= ord(ch) <= 0xFAFF or 0x20000 <= ord(ch) <= 0x2FFFF or
            0x30000 <= ord(ch) <= 0x323AF}


class Stream:
    def __init__(self):
        self.hash = hashlib.sha256(b'[')
        self.size = 1
        self.count = 0

    def add(self, value):
        raw = (b',' if self.count else b'') + encode(value)
        self.hash.update(raw)
        self.size += len(raw)
        self.count += 1

    def proof(self):
        self.hash.update(b']')
        return {'bytes': self.size + 1, 'sha256': self.hash.hexdigest()}


def verify(root, manifest, inventory):
    revised = 'chineseSearchRevisions' in manifest
    if not revised and not (FIELDS.keys() & manifest.keys()):
        return {}
    if any(type(manifest.get(k)) is not int or manifest[k] != v for k, v in FIELDS.items()):
        raise ValueError('invalid Chinese search capability')
    root = Path(root)
    version = manifest['version']
    base = root / version
    paths = {version + '/' + name for name in FILES}
    revisions = set()
    if revised:
        if type(manifest['chineseSearchRevisions']) is not int or manifest['chineseSearchRevisions'] != 1:
            raise ValueError('invalid Chinese revision capability')
        revision_path = version + '/zh-search/revisions.json'
        paths.add(revision_path)
    if {p for p in inventory if p.startswith(version + '/zh-search/')} != paths:
        raise ValueError('missing or extra Chinese search files')
    metadata = [Stream() for _ in range(ENTRY_COUNT)]
    terms = [Stream() for _ in range(TERM_COUNT)]
    supplements, learning, refs = defaultdict(list), defaultdict(list), defaultdict(list)
    for filename, dest in (('chinese-supplements.json', supplements),
                           ('japanese-learning.json', learning),
                           ('chinese-references.json', refs)):
        path = base / filename
        if path.exists():
            for row in read(path):
                dest[row['id']].append(row)
    with tempfile.TemporaryDirectory(prefix='zh-search-audit-', dir=root.parent) as tmp:
        with closing(sqlite3.connect(str(Path(tmp) / 'proof.sqlite'))) as db:
            db.execute('CREATE TABLE expected(text TEXT,id INTEGER,sense INTEGER,kind INTEGER,PRIMARY KEY(text,id,sense,kind)) WITHOUT ROWID')
            for path in sorted((base / 'entries').glob('*.json')):
                batch = []
                for entry in read(path):
                    eid = entry['id']
                    forms, readings = entry.get('forms', []), entry.get('readings', [])
                    def order(pair):
                        spelling, reading = pair
                        return (spelling == reading,
                                forms.index(spelling) if spelling in forms else len(forms),
                                readings.index(reading) if reading in readings else len(readings), pair)
                    pairs = sorted({(p['form'], p['reading']) for p in entry['pairs']}, key=order)
                    by_sense = defaultdict(list)
                    for item in entry.get('translations', []):
                        by_sense[item['master_sense']].extend((1, g['text'], None) for g in item['glosses'])
                        if item.get('review_status') == 'ai_revised_unreviewed':
                            for gloss in item['glosses']:
                                revisions.add((eid, item['master_sense'], unicodedata.normalize('NFKC', gloss['text']).strip()))
                    for item in supplements.get(eid, []):
                        by_sense[item['sense']].extend((2, g, None) for g in item['glosses'])
                    for item in learning.get(eid, []):
                        scope = {(p['form'], p['reading']) for p in item['pairs']}
                        by_sense[item['sense']].append((3, item['explanationZh'], scope))
                    scopes, rows = defaultdict(set), set()
                    def add(sense, kind, raw, allowed):
                        value = unicodedata.normalize('NFKC', raw).strip()
                        if allowed and term_buckets(value):
                            rows.add((value, eid, sense, kind))
                            scopes[(sense, kind)].update(allowed)
                    for sense in entry['senses']:
                        no = sense['id']
                        allowed = []
                        for i, (form, reading) in enumerate(pairs):
                            if all(not any(r['type'] == tag for r in sense['restrictions']) or
                                   any(r['type'] == tag and r['value'] == value for r in sense['restrictions'])
                                   for tag, value in (('stagk', form), ('stagr', reading))):
                                allowed.append(i)
                        for gloss in sense['glosses']:
                            if gloss['lang'] == 'zho':
                                add(no, 0, gloss['text'], allowed)
                        for kind, value, scope in by_sense.pop(no, []):
                            add(no, kind, value, [i for i in allowed if scope is None or pairs[i] in scope])
                    if by_sense:
                        raise ValueError('Chinese search source targets absent sense')
                    for record in refs.get(eid, []):
                        for ref in record['references']:
                            for value in ref['glosses']:
                                if ref.get('reviewStatus') == 'ai_revised_unreviewed':
                                    revisions.add((eid, 0, unicodedata.normalize('NFKC', value).strip()))
                                add(0, 4, value, list(range(len(pairs))))
                    if rows:
                        level = next((r['level'] for r in entry.get('levels', [])
                                      if r['level'] in ('N1','N2','N3','N4','N5')), '')
                        metadata[eid % ENTRY_COUNT].add(
                            [eid, level, pairs, [[no, kind, sorted(ids)] for (no, kind), ids in sorted(scopes.items())]])
                        batch.extend(rows)
                db.executemany('INSERT INTO expected VALUES(?,?,?,?)', batch)
            for value, records in groupby(db.execute('SELECT text,id,sense,kind FROM expected ORDER BY text,id,sense,kind'),
                                          key=lambda row: row[0]):
                row = [value, [r[1:] for r in records]]
                for bucket in term_buckets(value):
                    terms[bucket].add(row)
    for kind, streams in (('terms', terms), ('entries', metadata)):
        for bucket, stream in enumerate(streams):
            rel = f'{version}/zh-search/{kind}/{bucket}.json'
            if stream.proof() != inventory[rel]:
                raise ValueError('Chinese search projection differs: ' + rel)
    if revised:
        expected = Stream()
        for row in sorted(revisions):
            expected.add(row)
        if not revisions or expected.proof() != inventory[revision_path]:
            raise ValueError('Chinese revision index differs from source translations')
    return {p: inventory[p] for p in sorted(paths)}
