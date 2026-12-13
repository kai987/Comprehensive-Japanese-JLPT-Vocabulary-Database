"""Project a verified public catalog into small independent offline JLPT downloads.

No private input, SQLite database or source registry is required. Logical shards
keep the web reader's original shapes. Blocks combine small shards to avoid
thousands of Cache Storage operations per level.
"""
from collections import defaultdict
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import tempfile

LEVELS = ('N5', 'N4', 'N3', 'N2', 'N1')
BLOCK = 384 * 1024
LIMIT = 8 * 1024 * 1024
# The lightweight reader uses the existing flat fallback for these indexes.
OMIT = ('browseIndex', 'browseBlockSize', 'chineseIndex', 'chineseBucketCount',
        'learningIndex', 'learningCounts', 'posMembershipIndex')
SIDECARS = ('chinese-references.json', 'chinese-supplements.json',
            'japanese-learning.json', 'pitch-accent.json')
CREDITS = ('japanese/sources.json', 'pitch-accent-sources.json')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def proof(raw):
    return {'bytes': len(raw), 'sha256': digest(raw)}


def project(name, rows, memberships):
    """Preserve source order, including shared terms with multiple postings."""
    output = {level: [] for level in LEVELS}
    if name.startswith('zh-search/terms/'):
        for text, postings in rows:
            grouped = defaultdict(list)
            for posting in postings:
                for level in memberships.get(posting[0], ()):
                    grouped[level].append(posting)
            for level, matches in grouped.items():
                output[level].append([text, matches])
    else:
        field = 'id' if name in SIDECARS or name.startswith(('entries/', 'japanese/entries/', 'expression-examples/')) else (
            1 if name.startswith('search/') else 0)
        for row in rows:
            for level in memberships.get(row[field], ()):
                output[level].append(row)
    return output


def metadata(source, level, source_hash, shards):
    m = {k: v for k, v in source.items() if k not in OMIT}
    m.update(offlineLevel=level, sourceInventory=source_hash,
             version=digest(('level-1/'+source_hash+'/'+level).encode())[:20])
    def read(key):
        return json.loads(shards[key])
    ids = {r[0] for r in read('levels/'+level+'.json')}
    entries = {r['id']: r for k in shards if k.startswith('entries/') for r in read(k)}
    require(ids and set(entries) == ids and all(any(t['level'] == level for t in r.get('levels', []))
            for r in entries.values()), 'incomplete level entries')
    require({r[0] for r in read('pos/all.json')} == ids, 'level listing differs from entries')
    m['entries'] = m['levelCount'] = m['pitchAccentTargetCount'] = len(entries)
    if 'expressionExamples' in source:
        paths = [key for key in shards if key.startswith('expression-examples/')]
        count = sum(len(read(key)) for key in paths)
        if count:
            m['expressionExampleCount'] = count
        else:
            del m['expressionExamples'], m['expressionExampleCount']
            for key in paths:
                del shards[key]
    m['exampleCount'] = sum(bool(r.get('examples')) for r in entries.values())
    translated = {k for k, r in entries.items() if r.get('translations')}
    m['chineseCount'] = len(translated)
    refs, extra, notes, pitches = map(read, SIDECARS)
    m.update(chineseReferenceCount=len(refs), chineseReferenceOnlyCount=sum(r['id'] not in translated for r in refs),
             chineseCandidateCount=sum('candidate' in ref for r in refs for ref in r['references']),
             chineseSupplementCount=len(extra), chineseSupplementEntryCount=len({r['id'] for r in extra}),
             japaneseLearningNoteCount=len(notes), japaneseLearningEntryCount=len({r['id'] for r in notes}),
             pitchAccentEntryCount=len(pitches), pitchAccentPatternCount=sum(len(r['patterns']) for r in pitches))
    if not read('zh-search/revisions.json'):
        del m['chineseSearchRevisions']
        del shards['zh-search/revisions.json']
    index, definitions = [], []
    for bucket in range(256):
        rows = read(f'japanese/entries/{bucket}.json')
        values = [d for row in rows for d in row['definitions']]
        index.append([bucket, len(rows), len(values)])
        definitions.extend(values)
    shards['japanese/index.json'] = encode(index)
    m.update(japaneseEntryCount=sum(r[1] for r in index), japaneseDefinitionCount=len(definitions),
             japaneseCandidateCount=sum(d['status'] == 'candidate' for d in definitions),
             japaneseSupplementCount=sum(d['status'] == 'supplement' for d in definitions),
             japaneseReviewedCount=sum(d['reviewStatus'] == 'reviewed' for d in definitions))
    m['posCounts'] = {k: len(read('pos/'+k+'.json')) for k in source['posCounts']}
    m['kanaCounts'] = {k: len(read('kana/'+(k if k == 'other' else str(ord(k)))+'.json'))
                       for k in source['kanaCounts']}
    return m


def write_pack(folder, source, level, source_hash, producer, shards):
    m = metadata(source, level, source_hash, shards)
    version = m['version']
    target = folder / level
    blocks = target / version / 'blocks'
    blocks.mkdir(parents=True)
    raw = encode(m)
    (target/'manifest.json').write_bytes(raw)
    files, groups = {'manifest.json': proof(raw)}, {}
    parts, size, family = [], 0, None

    def flush():
        if not parts:
            return
        number = len(files)-1
        payload = b'{' + b','.join(parts) + b'}'
        require(len(payload) <= LIMIT, 'oversized offline block')
        packed = gzip.compress(payload, compresslevel=6, mtime=0)
        key = f'{version}/blocks/{number}.json'
        (target/(key+'.bin')).write_bytes(packed)
        files[key] = {**proof(payload), 'packedBytes': len(packed)}
        parts.clear()

    for key, data in sorted(shards.items()):
        prefix = key.split('/')[0]
        part = encode(key)+b':'+data
        if family != prefix or size+len(part) > BLOCK:
            flush()
            size = 0
        family = prefix
        groups[key] = len(files)-1
        parts.append(part)
        size += len(part)+1
    flush()
    inventory = encode(dict(schema=1, producer=producer, files=files, groups=groups))
    require(len(inventory) <= 2*1024*1024 and len(files) <= 1024, 'oversized offline inventory')
    (target/'catalog-integrity.json').write_bytes(inventory)
    return dict(level=level, entries=m['entries'], blocks=len(files)-1, inventory=digest(inventory),
                bytes=len(inventory)+sum(p.get('packedBytes', p['bytes']) for p in files.values()))


def build(root, destination):
    root, destination = Path(root), Path(destination)
    raw = (root/'catalog-integrity.json').read_bytes()
    inventory = json.loads(raw)
    source_hash = digest(raw)
    files = inventory['files']

    def read(name):
        path = root/name
        require(path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(root.resolve())
                and path.stat().st_size <= 32*1024*1024, 'unsafe input: '+name)
        data = path.read_bytes()
        require(proof(data) == files[name], 'source checksum mismatch: '+name)
        return data

    source = json.loads(read('manifest.json'))
    version = source['version']
    require(source['mode'] == 'public' and re.fullmatch('[a-f0-9]{20}', version), 'public catalog required')
    prefix = version+'/'
    memberships = defaultdict(set)
    output = {level: {} for level in LEVELS}
    for level in LEVELS:
        key = 'levels/'+level+'.json'
        rows = read(prefix+key)
        output[level][key] = rows
        for row in json.loads(rows):
            memberships[row[0]].add(level)
    for path in sorted(files):
        if not path.startswith(prefix):
            continue
        key = path[len(prefix):]
        if key in CREDITS:
            data = read(path)
            for shards in output.values():
                shards[key] = data
        elif key in SIDECARS or re.fullmatch(
                r'(?:(?:entries|japanese/entries|expression-examples|search|zh-search/terms|zh-search/entries|en-search/terms|en-search/pairs)/[0-9]+|'
                r'(?:pos|kana)/[a-z0-9-]+|zh-search/revisions|en-search/rank)\.json', key):
            for level, rows in project(key, json.loads(read(path)), memberships).items():
                output[level][key] = encode(rows)
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination) as tmp:
        staged = Path(tmp)/'packs'
        report = [write_pack(staged, source, level, source_hash, inventory['producer'], output[level])
                  for level in LEVELS]
        staged.rename(destination/source_hash)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('catalog', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.catalog, args.destination), indent=2))
