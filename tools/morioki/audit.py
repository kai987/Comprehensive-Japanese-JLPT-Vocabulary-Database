"""Verify every requested source key, segment checksum and audio pack. Write aggregate evidence only."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

from pack import digest
from publish import HOST, PUBLIC, ROOT, download
from render import catalog_sources, key

SITE = PUBLIC + '/Comprehensive-Japanese-JLPT-Vocabulary-Database/'
BASE = 'morioki/v1/'


def verify(catalog, r2=None):
    sources = catalog_sources(catalog)
    roots = json.loads((ROOT/'web/src/morioki-packs.json').read_bytes())
    expected = {'sentence': set(), 'reading': set()}
    for kind, texts in sources.items():
        expected['sentence' if kind == 'sentence' else 'reading'].update(key(kind, s) for s in texts)

    def asset(name, remote=False):
        if r2:
            return ((r2 if remote else ROOT/'web/public'/BASE) / name).read_bytes()
        url = (HOST if remote else SITE+BASE) + name
        code, raw = download(url)
        if code != 200:
            raise ValueError(f'HTTP {code} at {url}')
        return raw

    def group(task):
        kind, n, root = task
        raw = asset(root+'.json')
        if digest(raw) != root:
            raise ValueError('Wrong index '+root)
        index = json.loads(raw)
        pack = index['pack']
        data = asset(pack+'.bin', kind == 'sentence')
        if digest(data) != pack or len(data) != index['size']:
            raise ValueError('Wrong media object '+pack)
        offset = 0
        keys = {}
        for code, (start, size, checksum) in index['clips'].items():
            if int(code[:2], 16) != n or start != offset or not 0 < size <= 262144:
                raise ValueError('Invalid offset or index '+code)
            offset += size
            if digest(data[start:offset]) != checksum:
                raise ValueError('Invalid clip '+code)
            keys[code] = checksum
        if offset != len(data):
            raise ValueError('Unreferenced bytes '+pack)
        return kind, keys, len(data), len(raw)

    totals = {'reading': 0, 'sentence': 0, 'index': 0}
    actual = {kind: {} for kind in expected}
    tasks = [(kind, n, sha) for kind in expected for n, sha in enumerate(roots[kind])]
    if len(tasks) != 512:
        raise ValueError('Unexpected index count')
    with ThreadPoolExecutor(max_workers=5) as pool:
        for kind, keys, size, index_size in pool.map(group, tasks):
            totals[kind] += size
            totals['index'] += index_size
            actual[kind].update(keys)
    for kind in expected:
        if actual[kind].keys() != expected[kind]:
            raise ValueError(f'Missing or unexpected {kind} audio')
    counts = {k: len(v) for k, v in sources.items()}
    return {'mode':'local' if r2 else 'public', 'verified':counts, 'bytes':totals,
            'distinctMP3':{k:len(set(v.values())) for k,v in actual.items()}}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('catalog', type=Path)
    parser.add_argument('--r2', type=Path, help='Use local packaging output instead of public HTTP')
    args = parser.parse_args()
    print(json.dumps(verify(args.catalog, args.r2), sort_keys=True))
