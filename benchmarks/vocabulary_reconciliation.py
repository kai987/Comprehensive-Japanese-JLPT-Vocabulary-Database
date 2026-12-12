"""Replay the V1.17 Chinese editorial decisions against the pinned inputs and both public catalogs."""
import argparse
from collections import Counter
import json
from pathlib import Path

from benchmarks.chinese_correction_audit import CorrectionAudit, REVISED, file_info, load_catalog, require

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / 'validation/v1.17.0-chinese-reconciliation.json'
REGISTRY = ROOT / 'scripts/chinese-corrections.json'


def read(path):
    return json.loads(path.read_bytes())


def key(row):
    return row['id'], row['sourceSense']


def check(before, after, tomoshi, baseline, proposals):
    batch = read(LEDGER)
    for path, field in [(baseline, 'baselineSha256'), (proposals, 'proposalsSha256'), (tomoshi, 'sourceSha256')]:
        require(file_info(path)['sha256'] == batch[field], 'input fingerprint mismatch: '+field)
    old = {key(row): row for row in read(baseline)}
    records = CorrectionAudit(tomoshi, REGISTRY).records
    for identity, item in records.items():
        require(item['record']['sourceHash'] == item['actual_hash'], f'upstream record changed: {identity}')
    decisions = {key(row): row for row in batch['decisions']}
    require(len(decisions) == len(batch['decisions']), 'duplicate decision')
    expected, seen, changes = old.copy(), set(), {}
    counts = Counter()
    old_manifest, old_files = load_catalog(before)
    new_manifest, new_files = load_catalog(after)
    require(old_manifest['snapshot'] == new_manifest['snapshot'], 'different dictionary snapshots')
    left, right = before / old_manifest['version'], after / new_manifest['version']
    for suggestion in read(proposals):
        source = suggestion['source']
        tr = source['translation']
        eid, no = identity = suggestion['id'], tr['source_sense']
        require(identity not in seen and identity in records, f'unknown or repeated proposal: {identity}')
        seen.add(identity)
        original = records[identity]['translation']
        entry = next(row for row in read(left / 'entries' / f'{eid%1024}.json') if row['id'] == eid)
        require(source['forms'] == entry['forms'] and source['readings'] == entry['readings']
                and source['sense'] in entry['senses'] and tr['master_sense'] == source['sense']['id']
                and tr['glosses'] == original['glosses'], f'proposal source drift: {identity}')
        prior = old.get(identity)
        previous = tr if not prior else {**tr, 'review_status': REVISED,
                                        'glosses': [{'text': g} for g in prior['glosses']]}
        require(previous in entry['translations'], f'baseline translation mismatch: {identity}')
        if prior and prior['glosses'] == suggestion['glosses']:
            require(identity not in decisions, f'decision on identical gloss: {identity}')
            counts['identical'] += 1
            continue
        row = decisions.pop(identity)
        action = row['action']
        require(row['before'] == [g['text'] for g in previous['glosses']]
                and row['masterSense'] == tr['master_sense'] and row['proposed'] == suggestion['glosses']
                and row['sourceHash'] == records[identity]['actual_hash'], f'decision source mismatch: {identity}')
        require(action == ('add' if not prior else 'retain' if row['after'] == row['before'] else 'amend'),
                f'invalid action: {identity}')
        counts[action] += 1
        if action != 'retain':
            expected[identity] = dict(id=eid, sourceSense=no, sourceHash=row['sourceHash'], glosses=row['after'],
                                      method=batch['method'], reviewStatus=batch['reviewStatus'], reason=row['reason'])
            changes[identity] = {**tr, 'review_status': REVISED, 'glosses': [{'text': g} for g in row['after']]}
    require(not decisions and batch['counts'] == dict(counts, proposals=len(seen)), 'decision counts differ')
    require(expected == {k: v['record'] for k, v in records.items()}, 'unregistered change to correction registry')

    # Compare every entry byte for unchanged shards and the complete JSON of changed shards.
    def shards(root, files):
        prefix = root.name + '/entries/'
        return {name[len(prefix):]: proof for name, proof in files.items() if name.startswith(prefix)}
    old_shards, new_shards = shards(left, old_files), shards(right, new_files)
    require(old_shards and old_shards.keys() == new_shards.keys(), 'entry shard set differs')
    for name, proof in old_shards.items():
        if proof == new_shards[name]:
            continue
        rows = read(left / 'entries' / name)
        for entry in rows:
            for tr in entry.get('translations', []):
                identity = entry['id'], tr['source_sense']
                if identity in changes:
                    tr.update(changes.pop(identity))
        require(rows == read(right / 'entries' / name), 'unregistered public entry change: '+name)
    require(not changes, 'missing public translation changes')
    return {**batch['counts'], 'registry': len(records), 'entryShards': len(old_shards)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('before', 'after', 'tomoshi', 'baseline', 'proposals'):
        parser.add_argument(name, type=Path)
    print(json.dumps(check(**vars(parser.parse_args())), indent=2))
