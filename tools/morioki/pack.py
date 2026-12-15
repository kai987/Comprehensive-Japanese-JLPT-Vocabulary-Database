"""Package all three kinds of morioki audio for R2. Only the indexes go on Pages."""
import argparse
import json
from pathlib import Path
import subprocess

from render import ROOT, SAMPLE_HZ, BIT_RATE, binding, catalog_sources, digest, key, path_for, save

BUCKETS = {'reading': 2048, 'sentence': 256, 'dictation': 1}
# Original V3.2.0 vocabulary indexes cover all 237,272 unique readings.
READING_ROOTS = 'bdd209ad6b0eee1539bdd746e3e60c975aea48624a72bbabb14ec74813f1b84d'


def compact(value):
    return json.dumps(value, separators=(',', ':'), sort_keys=True).encode()


def bucket(code, count):
    return int(code[:3], 16) * count // 4096


def check_frames(raw, ms=None):
    # MPEG-1 Layer III, mono. At 44.1 kHz padding can change the size by one byte.
    pos = frames = 0
    while pos < len(raw):
        if (pos + 4 > len(raw) or raw[pos:pos+2] != b'\xff\xfb' or
                raw[pos+2] & 0xfd != 0x70 or raw[pos+3] & 192 != 192):
            raise ValueError('Unexpected 96 kbps MP3 encoding')
        pos += 144 * BIT_RATE * 1000 // SAMPLE_HZ + ((raw[pos+2] >> 1) & 1)
        frames += 1
    if not frames or pos != len(raw) or pos > 262144:
        raise ValueError('Invalid or truncated MP3')
    if ms is not None and (not 180 <= ms <= 30000 or not 0 <= frames * 1152000 / SAMPLE_HZ - ms <= 75):
        raise ValueError('MP3 duration mismatch')


def pack_group(clips, dest, pages):
    data = bytearray()
    records = {}
    for code, raw in clips:
        if code in records or not 0 < len(raw) <= 262144:
            raise ValueError('Duplicate or invalid clip')
        records[code] = [len(data), len(raw), digest(raw)]
        data.extend(raw)
    if not records or len(data) > 4 * 1024 * 1024:
        raise ValueError('Empty or oversized media pack')
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-f', 'mp3', '-i', 'pipe:0',
                    '-f', 'null', '-'], input=data, check=True)
    sha = digest(data)
    index = compact(dict(pack=sha, size=len(data), clips=records)) + b'\n'
    if len(index) > 65536:
        raise ValueError('Oversized index')
    save(dest / (sha+'.bin'), data)
    save(pages / (digest(index)+'.json'), index)
    return digest(index), len(data)


def clips_for(work, codes):
    for code in sorted(codes):
        source = path_for(work, code)
        raw = source.read_bytes()
        receipt = json.loads(source.with_suffix('.json').read_bytes())
        if len(raw) != receipt['bytes'] or digest(raw) != receipt['sha256'] or receipt['peak'] < 500:
            raise ValueError(f'Invalid clip {code}')
        check_frames(raw, receipt['ms'])
        yield code, raw


def retain_readings(pages):
    names = json.loads((ROOT/'web/src/morioki-packs.json').read_bytes())['reading']
    if digest(compact(names)) != READING_ROOTS:
        raise ValueError('Unexpected vocabulary release')
    total = 0
    for name in names:
        raw = (ROOT/'web/public/morioki/v1'/(name+'.json')).read_bytes()
        if digest(raw) != name:
            raise ValueError('Changed vocabulary index '+name)
        save(pages / (name+'.json'), raw)
        total += json.loads(raw)['size']
    return names, total


def build(catalog, work, output, reuse_readings=False):
    if json.loads((work/'source.json').read_bytes()) != binding():
        raise ValueError('Unexpected engine, catalog or model')
    sources = catalog_sources(catalog)
    pages = output/'pages'
    roots, stats = {}, {}
    for kind, count in BUCKETS.items():
        if kind == 'reading' and reuse_readings:
            roots[kind], stats['readingBytes'] = retain_readings(pages)
            continue
        groups = [[] for _ in range(count)]
        for text in sources[kind]:
            code = key(kind, text)
            groups[bucket(code, count)].append(code)
        results = [pack_group(clips_for(work, group), output/'r2', pages) for group in groups]
        roots[kind] = [sha for sha, _ in results]
        stats[kind+'Bytes'] = sum(size for _, size in results)
    manifest = compact(roots) + b'\n'
    stats.update(counts={k: len(v) for k, v in sources.items()}, source=binding(),
                 rootSHA256=digest(manifest),
                 pagesBytes=sum(p.stat().st_size for p in pages.iterdir()))
    if stats['pagesBytes'] > 50_000_000:
        raise ValueError('Unexpected Pages size')
    save(output/'morioki-packs.json', manifest)
    save(output/'audio-release.json', (json.dumps(stats, indent=2, sort_keys=True)+'\n').encode())
    return stats


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('catalog', type=Path)
    parser.add_argument('work', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--reuse-readings', action='store_true',
                        help='Reuse pinned V3.2.0 vocabulary indexes and only package sentences and dictation')
    args = parser.parse_args()
    print(build(args.catalog, args.work, args.output, args.reuse_readings))
