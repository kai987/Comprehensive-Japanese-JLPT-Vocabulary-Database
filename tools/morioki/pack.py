"""Package vocabulary for R2 and retain the existing examples and dictation audio."""
import argparse
import json
from pathlib import Path
import subprocess

from render import ROOT, WORD_HZ, WORD_RATE, binding, catalog_sources, digest, key, path_for, save

BUCKETS = {'reading': 2048, 'sentence': 256, 'dictation': 1}
# Pinned independently of the new manifest to prevent replacing existing sentences or prompts.
SENTENCE_ROOTS = 'b57f3224aac4981acc005dcf0434355225fada9cc3b3b7957bfd96b2d2df9bd2'
PROMPT_CHECKSUMS = 'bbd8bc761c1111c7fc756594ac9b65990213a77f9a558fe563070348931edf27'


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
        pos += 144 * WORD_RATE * 1000 // WORD_HZ + ((raw[pos+2] >> 1) & 1)
        frames += 1
    if not frames or pos != len(raw) or pos > 262144:
        raise ValueError('Invalid or truncated MP3')
    if ms is not None and (not 180 <= ms <= 30000 or not 0 <= frames * 1152000 / WORD_HZ - ms <= 75):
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


def words(work, codes):
    for code in sorted(codes):
        source = path_for(work, code)
        raw = source.read_bytes()
        receipt = json.loads(source.with_suffix('.json').read_bytes())
        if len(raw) != receipt['bytes'] or digest(raw) != receipt['sha256'] or receipt['peak'] < 500:
            raise ValueError(f'Invalid clip {code}')
        check_frames(raw, receipt['ms'])
        yield code, raw


def retain_audio(sources, pages):
    assets = ROOT/'web/public/morioki/v1'
    roots = json.loads((ROOT/'web/src/morioki-packs.json').read_bytes())

    def read(name, ext):
        raw = (assets / (name+ext)).read_bytes()
        if digest(raw) != name:
            raise ValueError('Changed source asset '+name)
        return raw

    sentences = roots['sentence']
    if digest(compact(sentences)) != SENTENCE_ROOTS:
        raise ValueError('Unexpected sentence release')
    sizes = []
    for name in sentences:
        raw = read(name, '.json')
        save(pages / (name+'.json'), raw)
        sizes.append(json.loads(raw)['size'])

    # V3.1 stored prompts alongside vocabulary. Rebuilds use the standalone prompt pack.
    previous = roots.get('dictation', roots['reading'])
    prompts = {}
    for code in sorted(key('dictation', text) for text in sources['dictation']):
        index = json.loads(read(previous[bucket(code, len(previous))], '.json'))
        start, length, sha = index['clips'][code]
        raw = read(index['pack'], '.bin')[start:start+length]
        if digest(raw) != sha:
            raise ValueError('Damaged dictation clip')
        prompts[code] = raw
    if digest(compact({k: digest(v) for k, v in prompts.items()})) != PROMPT_CHECKSUMS:
        raise ValueError('Unexpected prompt release')
    name, size = pack_group(prompts.items(), pages, pages)
    return {'sentence': sentences, 'dictation': [name]}, {'sentenceBytes': sum(sizes), 'dictationBytes': size}


def build(catalog, work, output):
    if json.loads((work/'source.json').read_bytes()) != binding():
        raise ValueError('Unexpected engine, catalog or model')
    sources = catalog_sources(catalog)
    pages = output/'pages'
    roots, stats = retain_audio(sources, pages)
    groups = [[] for _ in range(BUCKETS['reading'])]
    for text in sources['reading']:
        code = key('reading', text)
        groups[bucket(code, len(groups))].append(code)
    results = [pack_group(words(work, group), output/'r2', pages) for group in groups]
    roots['reading'] = [sha for sha, _ in results]
    manifest = compact(roots) + b'\n'
    stats.update(counts={k: len(v) for k, v in sources.items()}, readingSource=binding(),
                 readingBytes=sum(size for _, size in results), rootSHA256=digest(manifest),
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
    args = parser.parse_args()
    print(build(args.catalog, args.work, args.output))
