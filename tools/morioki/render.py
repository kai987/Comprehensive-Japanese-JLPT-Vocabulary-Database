"""Render the pinned public catalog on a Mac running AivisSpeech. Resume by content ID."""
import argparse
import hashlib
import io
import importlib
import json
import subprocess
import sys
import time
import wave
from array import array
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "web/public"))
morioki = importlib.import_module('morioki')

INVENTORY = 'e81c5a1a67fe5712f217eb3463a6ca130ed85275dcab1e312373ac96bcb637d7'
MODEL = 'baaae3c0-7b22-4605-8ba5-80c959b41a48'
ENGINE = '1.3.1'
MODEL_SHA256 = '352858a737b23fe0bd0b7bd73a4956be262aad9bb24a7bf0d1eae9a71a466469'
WORD_COUNT = 237272
BIT_RATE = 96
SAMPLE_HZ = 44100


def binding():
    return dict(engine=ENGINE, model=MODEL, modelSHA256=MODEL_SHA256,
                style=morioki.STYLE, speaker=morioki.SPEAKER, inventory=INVENTORY,
                speed=1, kbps=BIT_RATE, hz=SAMPLE_HZ, channels=1)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def catalog_sources(catalog):
    inventory = (catalog / 'catalog-integrity.json').read_bytes()
    if digest(inventory) != INVENTORY:
        raise ValueError('Catalog does not match the release')
    files = json.loads(inventory)['files']

    def read(path):
        data = (catalog / path).read_bytes()
        if files[path]['sha256'] != digest(data):
            raise ValueError('Catalog file changed: ' + path)
        return json.loads(data)

    prefix = read('manifest.json')['version'] + '/'
    def shard(key):
        return read(prefix + key + '.json')

    courses = json.loads((ROOT / 'web/src/progress-courses.json').read_bytes())
    course = {row[2] for c in courses for row in c['rows']}
    level_rows = {r[0]:r[2] for c in courses for r in shard('levels/' + c['level'])}
    if course != set(level_rows.values()) or len(level_rows) != 7777:
        raise ValueError('Unexpected JLPT catalog')
    readings = set()
    jlpt = set()
    listed = {row[0] for row in shard('pos/expression')}
    expressions = set()
    for i in range(1024):
        for entry in shard('entries/' + str(i)):
            readings.update(p['reading'] for p in entry['pairs'])
            if entry['id'] in level_rows:
                jlpt.update(p['reading'] for p in entry['pairs'])
            if entry['id'] in listed:
                listed.remove(entry['id'])
                expressions.update(p['reading'] for p in entry['pairs'])
    examples = [row for i in range(32) for row in shard('expression-examples/' + str(i))]
    sentences = {row['ja'] for row in examples}
    prompts = {row['kana'] for row in json.loads((ROOT / 'web/src/dictation.json').read_bytes())}
    counts = len(listed), len(course), len(expressions), len(expressions & course), len(sentences), len(prompts)
    if counts != (0, 6987, 14898, 136, 12019, 25):
        raise ValueError(f'Unexpected input counts {counts}')
    alternate = jlpt - course - expressions
    if len(jlpt) != 8391 or len(alternate) != 1379:
        raise ValueError('Unexpected alternate readings')
    if len(readings) != WORD_COUNT or readings & prompts or not course <= readings:
        raise ValueError('Unexpected vocabulary input')
    if not all(morioki.READING.fullmatch(text) for text in readings):
        raise ValueError('Unknown reading format')
    return {'reading': readings, 'dictation': prompts, 'sentence': sentences}


def key(kind, text):
    return digest((('sentence' if kind == 'sentence' else 'reading') + '\n' + text).encode())


def path_for(directory, code):
    return directory / 'clips' / code[:3] / (code + '.mp3')


def save(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    pending = path.with_suffix(path.suffix + '.tmp')
    pending.write_bytes(data)
    pending.replace(path)


def encode(raw):
    with wave.open(io.BytesIO(raw)) as wav:
        if wav.getsampwidth() != 2 or wav.getnchannels() != 1 or wav.getframerate() != SAMPLE_HZ:
            raise ValueError('Unexpected WAV')
        frames = wav.getnframes()
        samples = array('h', wav.readframes(frames))
        millis = round(1000 * frames / wav.getframerate())
        peak = max(map(abs, samples), default=0)
        if len(samples) != frames or not 180 <= millis <= 30000 or peak < 500:
            raise ValueError('Silent, incomplete or out-of-bounds WAV')
    mp3 = subprocess.run(['ffmpeg', '-nostdin', '-loglevel', 'error', '-i', 'pipe:0', '-map_metadata', '-1',
                          '-ac', '1', '-ar', str(SAMPLE_HZ), '-c:a', 'libmp3lame', '-b:a', f'{BIT_RATE}k',
                          '-id3v2_version', '0', '-write_xing', '0', '-f', 'mp3', 'pipe:1'], input=raw, stdout=subprocess.PIPE, check=True).stdout
    if len(mp3) < 500 or mp3[:3] != b'\xff\xfb\x70':
        raise ValueError('Invalid MP3')
    return mp3, {'ms': millis, 'peak': peak, 'wav': digest(raw), 'sha256': digest(mp3), 'bytes': len(mp3)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('catalog', type=Path)
    parser.add_argument('work', type=Path)
    parser.add_argument('--workers', type=int, choices=range(1, 5), default=2)
    parser.add_argument('--engine-port', type=int, action='append',
                        help='Repeat for multiple independent loopback engines. Workers are per engine.')
    parser.add_argument('--kind', choices=('reading', 'dictation', 'sentence'), action='append',
                        help='Render selected kinds only. Repeat to include another kind. Default: all.')
    args = parser.parse_args()
    ports = args.engine_port or [morioki.ENGINE_PORT]
    if len(set(ports)) != len(ports) or any(not 1 <= port <= 65535 for port in ports):
        parser.error('Expected distinct loopback ports')
    work = args.work
    work.mkdir(exist_ok=True, parents=True)
    target = work / 'source.json'
    if not target.exists() and (work/'clips').exists():
        raise ValueError('Unbound clips. Use a fresh work directory.')
    if target.exists() and json.loads(target.read_bytes()) != binding():
        raise ValueError('Source changed. Use a separate work directory.')
    save(target, json.dumps(binding(), sort_keys=True).encode())
    sources = catalog_sources(args.catalog)
    print({k:len(v) for k,v in sources.items()}, flush=True)
    queue = []
    selected = set(args.kind or sources)
    items = ((kind, text) for kind in selected for text in sources[kind])
    for kind, text in items:
        code = key(kind, text)
        path = path_for(work, code)
        receipt = path.with_suffix('.json')
        if path.exists() and receipt.exists():
            try:
                raw = path.read_bytes()
                meta = json.loads(receipt.read_bytes())
                if (digest(raw) == meta['sha256'] and len(raw) == meta['bytes'] and meta['peak'] >= 500
                        and 180 <= meta['ms'] <= 30000 and raw[:3] == b'\xff\xfb\x70'):
                    continue
            except (ValueError, KeyError, TypeError):
                pass
        queue.append((text, code, path))
    if queue:
        from reuse import restore
        size = len(queue)
        queue = restore(queue, save, work, args.workers)
        print('reused', size-len(queue), 'remaining', len(queue), flush=True)
    if not queue:
        return 0
    model = Path.home() / 'Library/Application Support/AivisSpeech-Engine/Models' / (MODEL + '.aivmx')
    if digest(model.read_bytes()) != MODEL_SHA256:
        raise ValueError('Check the installed voice model')
    for port in ports:
        if json.loads(morioki.engine('GET', '/version', port=port)) != ENGINE:
            raise ValueError('Check engine version')
    queue.sort(key=lambda row: (row[0] not in sources["dictation"], row[1]))
    start = time.monotonic()
    print('pending',len(queue),flush=True)

    def render(row, port):
        text, code, path = row
        for attempt in range(3):
            try:
                if (work/'pause').exists():
                    return 'paused'
                raw = morioki.synthesize(text, 1, port=port)
                mp3, meta = encode(raw)
                save(path, mp3)
                save(path.with_suffix('.json'), json.dumps(meta, sort_keys=True).encode())
                return 'done'
            except Exception as e:
                if attempt == 2:
                    print('Failed',code,type(e).__name__,str(e)[:100],flush=True)
                    return 'error'
                time.sleep(1+attempt)
    with ThreadPoolExecutor(max_workers=args.workers * len(ports)) as pool:
        failed = complete = consecutive = 0
        it = iter(queue)
        # One queue owns every key. Refill only the engine that just finished.
        pending = {pool.submit(render, row, port): port
                   for port in ports * args.workers if (row := next(it, None))}
        while pending:
            future = next(as_completed(pending))
            port = pending.pop(future)
            status = future.result()
            if status == 'error':
                failed += 1
                consecutive += 1
            elif status == 'done':
                complete += 1
                consecutive = 0
                if complete <= 3 or complete % 100 == 0:
                    print(complete,'ok',failed,'failed',round(time.monotonic()-start,2),'s',flush=True)
            if consecutive >= 4 or status == 'paused':
                raise SystemExit('Stopped. Run again to resume.')
            row = next(it, None)
            if row:
                pending[pool.submit(render, row, port)] = port
    print(complete,'ok',failed,'failed',flush=True)
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
