"""Publish immutable audio packs to the isolated R2 bucket, then verify public bytes."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse
import hashlib
import json
import os
import subprocess
import time

HOST = 'https://jlpt-morioki-audio.kai987.workers.dev/v1/'
PUBLIC = 'https://kai987.github.io'
BUCKET = 'jlpt-morioki-audio'
ROOT = Path(__file__).resolve().parents[2]


def download(url, *, span=None):
    cmd = ['curl', '-sS', '--max-time', '60', '--retry', '3', '--retry-delay', '2',
           '-H', 'Origin: '+PUBLIC, '-w', '%{response_code}']
    if span:
        cmd += ['--range', span]
    response = subprocess.run(cmd+[url], check=True, stdout=subprocess.PIPE).stdout
    return int(response[-3:]), response[:-3]


def check(path, upload=False):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if path.name != digest+'.bin':
        raise ValueError('Unexpected filename '+path.name)
    url = HOST + path.name
    code, raw = download(url)
    if code == 404 and upload:
        for attempt in range(3):
            command = [os.environ.get('WRANGLER', 'wrangler'), 'r2', 'object', 'put',
                       f'{BUCKET}/v1/{path.name}', '--file', str(path.resolve()), '--remote',
                       '--content-type', 'application/octet-stream']
            if subprocess.run(command, cwd=path.parent, stdout=subprocess.DEVNULL).returncode == 0:
                break
            time.sleep(5 * (attempt+1))
        code, raw = download(url)
    if code != 200 or hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f'R2 object {path.name} missing or changed (HTTP {code})')
    code, part = download(url, span='93-234')
    if code != 206 or part != raw[93:235]:
        raise ValueError(f'R2 range failed for {path.name} (HTTP {code})')
    return digest, len(raw)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--upload', action='store_true', help='Upload only absent objects with Wrangler')
    parser.add_argument('--kind', choices=('reading', 'sentence', 'dictation'), action='append',
                        help='Repeat to select pack kinds. Default: all.')
    args = parser.parse_args()
    paths = sorted(args.directory.glob('*.bin'))
    roots = json.loads((ROOT/'web/src/morioki-packs.json').read_bytes())
    kinds = set(args.kind or roots)
    expected = set()
    for kind in kinds:
        if len(roots[kind]) != {'reading': 2048, 'sentence': 256, 'dictation': 1}[kind]:
            raise ValueError('Unexpected pack count')
        for sha in roots[kind]:
            index = (ROOT/'web/public/morioki/v1'/(sha+'.json')).read_bytes()
            if hashlib.sha256(index).hexdigest() != sha:
                raise ValueError('Changed index')
            expected.add(json.loads(index)['pack'])
    if expected != {p.stem for p in paths}:
        raise ValueError('Unexpected upload files')
    with ThreadPoolExecutor(max_workers=3) as pool:
        receipts = {}
        for sha, size in pool.map(lambda p: check(p, args.upload), paths):
            receipts[sha] = size
            if len(receipts) % 16 == 0:
                print(len(receipts), 'packs verified', flush=True)
    print('Verified', len(receipts), 'R2 packs,', sum(receipts.values()), 'bytes')
