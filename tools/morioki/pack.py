"""Assemble only complete audio releases. R2 holds sentence bytes, Pages holds readings and indexes."""
import argparse
import json
from pathlib import Path
import subprocess

from render import INVENTORY, MODEL, ENGINE, catalog_sources, digest, key, path_for, save, morioki

MODEL_SHA256 = '352858a737b23fe0bd0b7bd73a4956be262aad9bb24a7bf0d1eae9a71a466469'


def compact(value):
    return (json.dumps(value, ensure_ascii=False, separators=(',', ':'), sort_keys=True) + '\n').encode()


def check_frames(raw, sentence, ms):
    # MPEG-2 Layer III, 24 kHz, CBR mono with 576 samples per frame.
    stride = 144 if sentence else 96
    head = b'\xff\xf3\x64' if sentence else b'\xff\xf3\x44'
    if not raw or len(raw) > 262144 or len(raw) % stride or not 180 <= ms <= 30000:
        raise ValueError('Invalid MP3 size or duration')
    if not 0 <= 24 * (len(raw) // stride) - ms <= 75:
        raise ValueError('MP3 duration mismatch')
    for i in range(0, len(raw), stride):
        if raw[i:i+3] != head or raw[i+3] & 192 != 192:
            raise ValueError('Unexpected MP3 encoding')


def pack_group(work, codes, sentence, dest, pages):
    data = bytearray()
    records = {}
    for code in sorted(codes):
        source = path_for(work, code)
        raw = source.read_bytes()
        receipt = json.loads(source.with_suffix('.json').read_bytes())
        if len(raw) != receipt['bytes'] or digest(raw) != receipt['sha256'] or receipt['peak'] < 500:
            raise ValueError(f'Invalid clip {code}')
        check_frames(raw, sentence, receipt['ms'])
        records[code] = [len(data), len(raw), receipt['sha256']]
        data.extend(raw)
    if not records or len(data) > 4 * 1024 * 1024:
        raise ValueError('Empty or oversized media pack')
    # Decode the full sequence in addition to verifying the individual frames.
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-f', 'mp3', '-i', 'pipe:0',
                    '-f', 'null', '-'], input=data, check=True)
    sha = digest(data)
    index = compact(dict(pack=sha, size=len(data), clips=records))
    save(dest / (sha+'.bin'), data)
    save(pages / (digest(index)+'.json'), index)
    return digest(index), len(data)


def build(catalog, work, output):
    binding = json.loads((work/'source.json').read_bytes())
    if binding != dict(engine=ENGINE, model=MODEL, modelSHA256=MODEL_SHA256, style=morioki.STYLE,
                       speaker=morioki.SPEAKER, inventory=INVENTORY, speed=1,
                       rates={'sentences': 48, 'readings': 32}):
        raise ValueError('Unexpected engine, catalog or model')
    sources = catalog_sources(catalog)
    pages = output/'pages'
    r2 = output/'r2'
    roots = {}
    stats = {'counts': {k: len(v) for k, v in sources.items()}, 'source': binding}
    for sentence in [False, True]:
        kind = 'sentence' if sentence else 'reading'
        keys = [key(group, s) for group, texts in sources.items() if (group == 'sentence') == sentence for s in texts]
        if len(set(keys)) != (12019 if sentence else 23153):
            raise ValueError('Unexpected audio key count')
        groups = [[] for _ in range(256)]
        for code in keys:
            groups[int(code[:2], 16)].append(code)
        results = [pack_group(work, group, sentence, r2 if sentence else pages, pages) for group in groups]
        roots[kind] = [sha for sha, _ in results]
        stats[kind+'Bytes'] = sum(size for _, size in results)
    stats['rootSHA256'] = digest(compact(roots))
    stats['pagesBytes'] = sum(p.stat().st_size for p in pages.iterdir())
    if stats['pagesBytes'] > 180_000_000:
        raise ValueError('Audio would leave insufficient headroom for the Pages site')
    save(output/'morioki-packs.json', compact(roots))
    save(output/'audio-release.json', (json.dumps(stats, indent=2, sort_keys=True)+'\n').encode())
    return stats


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('catalog', type=Path)
    parser.add_argument('work', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    print(build(args.catalog, args.work, args.output))
