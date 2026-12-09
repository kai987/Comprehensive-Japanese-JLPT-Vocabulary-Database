"""Reproduce the pinned UniDic excerpt from the official, hash-checked lex.csv.

The lexicon is obtained from the official full archive. This command never
updates the upstream version/hash and does not download or infer accent data.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path

from . import pitch_accent as pitch


def extract(csv_path, catalog, output):
    csv_path, catalog, output = Path(csv_path), Path(catalog), Path(output)
    lock = pitch.read(pitch.LOCK)
    sha = hashlib.sha256()
    with csv_path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            sha.update(chunk)
    pitch.require(csv_path.stat().st_size == lock['lexiconBytes'] and sha.hexdigest() == lock['lexiconSha256'],
                  'original UniDic lex.csv does not match the pinned official source')
    manifest = pitch.read(catalog / 'manifest.json')
    wanted = set()
    for path in sorted((catalog / manifest['version'] / 'entries').glob('*.json')):
        for entry in pitch.read(path):
            if pitch.target_entry(entry):
                actual = set(entry['forms'] or entry['readings'])
                wanted.update((p['form'], pitch.kana(p['reading'])) for p in entry['pairs'] if p['form'] in actual)
    rows = []
    with csv_path.open(encoding='utf-8', newline='') as stream:
        for number, raw in enumerate(stream, 1):
            values = next(csv.reader([raw]))
            pitch.require(len(values) == 33, 'unexpected upstream CSV schema')
            if (values[14], values[25]) in wanted:
                row = {'line': number, 'csv': raw.rstrip('\r\n')}
                if pitch.source_record(row):
                    rows.append(row)
    pitch.require(number == lock['lexiconRows'], 'upstream CSV line count changed')
    encoded = (json.dumps(rows, ensure_ascii=False, separators=(',', ':')) + '\n').encode('utf-8')
    pitch.require(hashlib.sha256(encoded).hexdigest() == lock['excerptSha256'] and len(rows) == lock['excerptRows'],
                  'scope/source excerpt changed; explicitly review a source-lock update before publishing')
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('xb') as stream:
        stream.write(encoded)
    return {'rows': len(rows), 'bytes': len(encoded), 'sha256': hashlib.sha256(encoded).hexdigest()}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--csv', type=Path, required=True)
    parser.add_argument('--catalog', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(extract(args.csv, args.catalog, args.output)))
