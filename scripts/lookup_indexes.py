"""Optional web indexes derived from verified, SDK-compatible public files."""
import json

try:
    from .pos_index import POS_GROUPS
    from .japanese_learning import FILENAME, canonical
except ImportError:
    from pos_index import POS_GROUPS
    from japanese_learning import FILENAME, canonical


# Many JMdict IDs are multiples of ten. A prime modulus avoids empty odd buckets.
BUCKETS = 127
LEARNING_FILES = frozenset(f'learning/{i}.json' for i in range(BUCKETS))
POS_FILES = frozenset(f'pos-ids/{pos}.json' for pos in POS_GROUPS)


def validate_capabilities(m):
    if 'posMembershipIndex' in m:
        if type(m['posMembershipIndex']) is not int or m['posMembershipIndex'] != 1 or m.get('posIndex') is not True:
            raise ValueError('invalid POS membership capability')
    if 'learningIndex' not in m and 'learningCounts' not in m:
        return
    counts = m.get('learningCounts')
    if (type(m.get('learningIndex')) is not int or m['learningIndex'] != 1
            or m.get('japaneseLearning') != 1 or not isinstance(counts, list) or len(counts) != BUCKETS
            or not all(isinstance(pair, list) and len(pair) == 2 and all(type(n) is int for n in pair)
                       and (pair == [0, 0] or 0 < pair[0] <= pair[1]) for pair in counts)
            or sum(p[0] for p in counts) != m.get('japaneseLearningEntryCount')
            or sum(p[1] for p in counts) != m.get('japaneseLearningNoteCount')):
        raise ValueError('invalid learning bucket counts or capability')


def write_indexes(root, manifest):
    """Regenerate on both core cache hits and misses. Do not change legacy rows."""
    (root / 'pos-ids').mkdir()
    for pos in POS_GROUPS:
        rows = json.loads((root / 'pos' / f'{pos}.json').read_bytes())
        ids = sorted(row[0] for row in rows)
        deltas = [eid - (ids[i - 1] if i else 0) for i, eid in enumerate(ids)]
        (root / 'pos-ids' / f'{pos}.json').write_bytes(canonical(deltas))
    result = {'posMembershipIndex': 1}
    if manifest.get('japaneseLearning') == 1:
        (root / 'learning').mkdir()
        buckets = [[] for _ in range(BUCKETS)]
        for row in json.loads((root / FILENAME).read_bytes()):
            buckets[row['id'] % BUCKETS].append(row)
        counts = []
        for i, rows in enumerate(buckets):
            (root / 'learning' / f'{i}.json').write_bytes(canonical(rows))
            counts.append([len({row['id'] for row in rows}), len(rows)])
        result.update(learningIndex=1, learningCounts=counts)
    return result


def validate_membership(root, pos, rows):
    from itertools import accumulate
    values = json.loads((root / 'pos-ids' / f'{pos}.json').read_bytes())
    if (not isinstance(values, list) or len(values) != len(rows)
            or any(type(n) is not int or n <= 0 for n in values)
            or list(accumulate(values)) != sorted(row[0] for row in rows)):
        raise ValueError(f'POS membership differs from source: {pos}')


def validate_learning_buckets(root, manifest):
    # Each shard must reproduce the exact verified flat rows, including order,
    # scalar types and all hashes. No extra fields or duplicate keys are allowed.
    buckets = [[] for _ in range(BUCKETS)]
    for row in json.loads((root / FILENAME).read_bytes()):
        buckets[row['id'] % BUCKETS].append(row)
    for i, rows in enumerate(buckets):
        counts = [len({r['id'] for r in rows}), len(rows)]
        if (manifest['learningCounts'][i] != counts
                or (root / 'learning' / f'{i}.json').read_bytes() != canonical(rows)):
            raise ValueError(f'learning bucket differs from full sidecar: {i}')
