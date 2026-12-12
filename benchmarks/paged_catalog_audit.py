"""Independent paging proof from retained legacy outputs, not exporter helpers."""
import hashlib
import json
from pathlib import Path

LEVELS = ('all', 'N1', 'N2', 'N3', 'N4', 'N5')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def same_json(left, right):
    # Python equality conflates true, 1 and 1.0. Compare independently encoded
    # JSON values so an altered type cannot satisfy the legacy-content proof.
    options = {'sort_keys': True, 'separators': (',', ':'), 'allow_nan': False}
    return json.dumps(left, **options) == json.dumps(right, **options)


def audit(root, manifest, inventory):
    root = Path(root)
    version = manifest['version']
    base = root / version
    expected_files = set()
    proof = {'combinations': 0, 'indexed_rows': 0, 'chinese_buckets': 0}
    if 'browseIndex' in manifest:
        require(type(manifest['browseIndex']) is int and manifest['browseIndex'] == 1,
                'unsupported browse extension')
        size = manifest.get('browseBlockSize')
        require(type(size) is int and size == 960, 'unexpected browse block size')
        positions = tuple(manifest['posCounts'])
        require('all' in positions, 'legacy all-position index missing')
        members = {pos: {row[0] for row in read(base / 'pos' / (pos + '.json'))}
                   for pos in positions if pos != 'all'}
        scopes = [('all', None)] + [('other' if group == 'other' else str(ord(group)), group)
                                    for group in manifest['kanaCounts']]
        for scope, group in scopes:
            tables = {}
            for level in LEVELS:
                relative = version + '/browse/' + scope + '-' + level + '.json'
                expected_files.add(relative)
                rows = read(root / relative)
                require(isinstance(rows, list) and all(isinstance(row, list) and len(row) in (2, 3) for row in rows),
                        'invalid browse count table')
                require(len(rows) == len(positions) and {row[0] for row in rows} == set(positions),
                        'duplicate or missing browse position')
                tables[level] = {row[0]: row for row in rows}
            kana_rows = read(base / 'kana' / (scope + '.json')) if group is not None else None
            for position in positions:
                # Global browse uses the exact old POS rows, including their
                # representative spelling/reading; kana browse filters by ID.
                old = read(base / 'pos' / (position + '.json')) if group is None else (
                    kana_rows if position == 'all' else [row for row in kana_rows if row[0] in members[position]])
                for level in LEVELS:
                    expected = old if level == 'all' else [row for row in old if row[3] == level]
                    total = len(expected)
                    proof['combinations'] += 1
                    proof['indexed_rows'] += total
                    record = tables[level][position]
                    require(same_json(record[:2], [position, total]),
                            'browse total differs from legacy index')
                    if total <= size:
                        require(len(record) == 3 and same_json(record[2], expected),
                                'inline browse rows differ from legacy order/display pairs')
                    else:
                        require(len(record) == 2, 'large browse combination must use blocks')
                        for offset in range(0, total, size):
                            relative = f'{version}/browse/{scope}-{level}-{position}-{offset // size}.json'
                            expected_files.add(relative)
                            require(same_json(read(root / relative), expected[offset:offset + size]),
                                    'browse block differs from legacy order/display pairs: ' + relative)
    else:
        require('browseBlockSize' not in manifest, 'orphan browse block capability')
    if 'chineseIndex' in manifest:
        require(type(manifest['chineseIndex']) is int and manifest['chineseIndex'] == 1 and
                type(manifest.get('chineseBucketCount')) is int and manifest['chineseBucketCount'] == 64,
                'unsupported Chinese bucket extension')
        refs = read(base / 'chinese-references.json')
        supplements = read(base / 'chinese-supplements.json')
        index = []
        for bucket in range(64):
            reference_rows = [row for row in refs if row['id'] % 64 == bucket]
            supplement_rows = [row for row in supplements if row['id'] % 64 == bucket]
            for kind, expected in (('references', reference_rows), ('supplements', supplement_rows)):
                relative = f'{version}/chinese/{kind}/{bucket}.json'
                expected_files.add(relative)
                require(same_json(read(root / relative), expected),
                        'Chinese bucket differs from complete legacy records: ' + relative)
            index.append([bucket, len(reference_rows), len(supplement_rows), len({row['id'] for row in supplement_rows})])
        relative = version + '/chinese/index.json'
        expected_files.add(relative)
        require(same_json(read(root / relative), index), 'Chinese bucket count index differs')
        proof['chinese_buckets'] = 64
    else:
        require('chineseBucketCount' not in manifest, 'orphan Chinese bucket capability')
    if 'chineseSearch' in manifest:
        # Independently reconstruct every new posting and pair scope before the
        # historical comparison can exclude the extension.
        from scripts.chinese_search_validate import verify as verify_search
        expected_files.update(verify_search(root, manifest, inventory))
    if 'englishSearch' in manifest:
        from scripts.english_search_validate import verify as verify_english
        expected_files.update(verify_english(root, manifest, inventory))
    if 'posMembershipIndex' in manifest:
        require(same_json(manifest['posMembershipIndex'], 1) and manifest.get('posIndex') is True,
                'unsupported POS membership extension')
        for pos, total in manifest['posCounts'].items():
            if pos == 'all':
                continue
            ids = sorted(row[0] for row in read(base / 'pos' / (pos + '.json')))
            relative = f'{version}/pos-ids/{pos}.json'
            expected_files.add(relative)
            require(len(ids) == total and same_json(read(root / relative),
                    [current - previous for previous, current in zip([0] + ids, ids)]),
                    'POS membership differs from legacy IDs: ' + pos)
    if 'learningIndex' in manifest or 'learningCounts' in manifest:
        require(same_json(manifest.get('learningIndex'), 1) and same_json(manifest.get('japaneseLearning'), 1),
                'unsupported learning extension')
        counts, combined = [], []
        for bucket in range(127):
            relative = f'{version}/learning/{bucket}.json'
            expected_files.add(relative)
            part = read(root / relative)
            require(isinstance(part, list) and all(row['id'] % 127 == bucket for row in part),
                    'wrong learning bucket')
            require(part == sorted(part, key=lambda row: (row['id'], row['sense'])), 'unordered learning bucket')
            combined.extend(part)
            counts.append([len({row['id'] for row in part}), len(part)])
        combined.sort(key=lambda row: (row['id'], row['sense']))
        require(same_json(counts, manifest.get('learningCounts')) and
                same_json(combined, read(base / 'japanese-learning.json')),
                'sharded learning notes differ from complete legacy records')
    prefixes = tuple(version + '/' + name + '/' for name in ('browse', 'chinese', 'pos-ids', 'learning', 'zh-search', 'en-search'))
    actual_files = {path for path in inventory if path.startswith(prefixes)}
    require(actual_files == expected_files, 'unregistered, missing or extra paging files')
    files = {}
    for relative in sorted(expected_files):
        path = root / relative
        require(path.is_file() and not path.is_symlink(), 'invalid paging file')
        raw = path.read_bytes()
        files[relative] = {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
        require(same_json(files[relative], inventory[relative]), 'paging bytes differ from sealed inventory')
    return {**proof, 'files': sorted(files), 'file_count': len(files),
            'bytes': sum(row['bytes'] for row in files.values()),
            'files_sha256': hashlib.sha256(json.dumps(files, sort_keys=True, separators=(',', ':')).encode()).hexdigest()}
