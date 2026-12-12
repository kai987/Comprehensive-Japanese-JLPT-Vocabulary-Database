"""Audit the fixed listening prompts against the published catalog, without fetching audio."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def audit(catalog):
    raw = (catalog / 'catalog-integrity.json').read_bytes()
    files = json.loads(raw)['files']

    def read(path):
        data = (catalog / path).read_bytes()
        if files[path] != {'sha256': digest(data), 'bytes': len(data)}:
            raise ValueError(f'Catalog integrity failure at {path}')
        return json.loads(data)

    meta = read('manifest.json')
    version = meta['version']
    levels = {f'N{n}': read(f'{version}/levels/N{n}.json') for n in range(1, 6)}
    pitch = {p['id']: p['patterns'] for p in read(f'{version}/pitch-accent.json')}
    prompts = (Path(__file__).resolve().parents[1] / 'web/src/dictation.json').read_bytes()
    rows = json.loads(prompts)
    if (Counter(row['level'] for row in rows) != {key: 5 for key in levels}
            or len({row['source'] for row in rows}) != 25 or len({row['id'] for row in rows}) != 25):
        raise ValueError('Expected five distinct targets per level')
    records = []
    for row in rows:
        entry_id, form, reading = row['id'], row['form'], row['reading']
        path = f'{version}/entries/{entry_id % 1024}.json'
        entry, = [e for e in read(path) if e['id'] == entry_id]
        sense, = [s for s in entry['senses'] if s['id'] == row['sense']]
        example, = [e for e in entry['examples'] if e['source_type'] == 'tat'
                    and e['source_id'] == row['source'] and e['sense'] == sense['id']]
        restricted = sense['restrictions']
        if ([entry_id, form, reading] not in levels[row['level']]
                or not any(p['form'] == form and p['reading'] == reading for p in entry['pairs'])
                or not row['source'].isascii() or not row['source'].isdigit()
                or example['target'] != form or example['ja'] != row['ja']
                or row['ja'].count(form) != 1 or row['kana'].count(reading) != 1
                or any(r['type'] not in ('stagk', 'stagr') for r in restricted)):
            raise ValueError(f'Mismatched example for entry {entry_id}')
        for kind, value in [('stagk', form), ('stagr', reading)]:
            allowed = {r['value'] for r in restricted if r['type'] == kind}
            if allowed and value not in allowed:
                raise ValueError(f'Restricted sense for entry {entry_id}')
        patterns = [p for p in pitch.get(entry_id, []) if p['form'] == form and p['reading'] == reading
                    and sense['id'] in p['senseIds']]
        records.append({
            'level': row['level'], 'id': entry_id, 'form': form, 'reading': reading, 'sense': sense['id'],
            'source': 'https://tatoeba.org/en/sentences/show/' + row['source'],
            'shard': path, 'shardSha256': files[path]['sha256'],
            'transcriptSha256': digest(row['ja'].encode()), 'kanaSha256': digest(row['kana'].encode()),
            'writtenPitchSourceRows': [[r['rowSha256'] for r in p['sourceRows']] for p in patterns],
        })
    return {
        'version': version, 'snapshot': meta['snapshot'], 'inventorySha256': digest(raw),
        'promptsSha256': digest(prompts), 'credits': {k: meta['credits'][k] for k in ('dictionary', 'examples', 'levels')},
        'textTerms': 'https://www.edrdg.org/wiki/Tanaka_Corpus.html',
        'writtenPitch': 'UniDic 2025.12, BSD-3-Clause. See licenses/unidic-2025.12.',
        'derivation': 'Japanese source text unchanged. Project kana cues and temporary masked targets.',
        'recordings': [], 'audioRights': 'No audio imported or redistributed. Text rights are separate.',
        'verification': 'Automated binding checks only. No human approval or listening claim.',
        'records': records,
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('catalog', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(audit(args.catalog), indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
