"""Source-backed dictionary-form pitch accents for exact N1–N5 spelling pairs.

The input excerpt contains unchanged CSV records from a pinned UniDic lexicon.
No accent inference, conjugation generation, reading aliases or fuzzy matching.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

try:
    from . import japanese_layer as ja
except ImportError:
    import japanese_layer as ja

SCHEMA = 1
DATA = Path(__file__).with_name('pitch-accent-unidic.json')
LOCK = Path(__file__).with_name('pitch-accent-source.json')
FILES = ('pitch-accent.json', 'pitch-accent-sources.json')
FIELDS = ('pitchAccent', 'pitchAccentEntryCount', 'pitchAccentPatternCount', 'pitchAccentTargetCount')
LEVELS = frozenset(('N1', 'N2', 'N3', 'N4', 'N5'))
MAX_BYTES = 16 * 1024 * 1024
MAX_ENTRIES = 10000
SMALL = frozenset('ァィゥェォャュョヮ')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def kana(value):
    return ''.join(chr(ord(c) + 96) if '\u3041' <= c <= '\u3096' else c
                   for c in unicodedata.normalize('NFC', value))


def morae(value):
    result = []
    for char in value:
        require('\u30a1' <= char <= '\u30fa' or char == 'ー', 'unsupported pitch pronunciation')
        if char in SMALL:
            require(result and result[-1] not in ('ッ', 'ン', 'ー') and len(result[-1]) == 1,
                    'invalid contracted mora')
            result[-1] += char
        else:
            # ッ, ン, ー, and lexical ヵ/ヶ each occupy their own mora.
            result.append(char)
    require(bool(result) and len(result) <= 40, 'invalid pronunciation length')
    return result


def target_entry(entry):
    return bool({r['level'] for r in entry.get('levels', [])} & LEVELS)


def target_projection(entry):
    """Bind actual spellings, readings, inherited POS and sense restrictions."""
    return {'id': entry['id'], 'forms': entry['forms'], 'readings': entry['readings'],
            'pairs': sorted(entry['pairs'], key=lambda p: (p['form'], p['reading'])),
            'levels': sorted({r['level'] for r in entry.get('levels', [])}),
            'senses': [{'id': s['id'], 'pos': ja.effective_pos(entry, s),
                        'restrictions': s.get('restrictions', [])}
                       for s in entry['senses'] if any(g['text'].strip() for g in s['glosses'])]}


def source_record(raw):
    """Admit base forms with accent data; exclude proper names and sound changes."""
    require(isinstance(raw, dict) and set(raw) == {'line', 'csv'} and
            type(raw['line']) is int and raw['line'] > 0 and isinstance(raw['csv'], str),
            'invalid UniDic excerpt record')
    rows = list(csv.reader([raw['csv']]))
    require(len(rows) == 1 and len(rows[0]) == 33, 'unexpected UniDic 2025.12 columns')
    r = rows[0]
    if (r[0] != r[14] or r[12] != r[14] or r[24] != r[25] or r[13] != r[15]
            or r[9] not in ('*', '終止形-一般') or r[30] != '*'
            or r[5] == '固有名詞' or r[4] in ('補助記号', '記号', '空白')
            or r[18] not in ('*', '基本形') or r[20] not in ('*', '基本形')
            or not re.fullmatch(r'\d+(,\d+)*', r[28])):
        return None
    try:
        pronunciation = morae(r[15])
        if len(pronunciation) != len(morae(r[25])):
            return None
    except ValueError:
        return None
    accents = [int(n) for n in r[28].split(',')]
    if len(set(accents)) != len(accents) or max(accents) > len(pronunciation):
        return None
    require(r[31].isdigit() and r[32].isdigit(), 'invalid UniDic lexical identifiers')
    return {'form': r[14], 'reading': r[25], 'pronunciation': r[15],
            'morae': pronunciation, 'accentTypes': accents, 'pos': r[4:8],
            'conjugationType': r[8], 'lemma': r[11], 'lemmaId': r[32],
            'accentConnection': r[29],
            'evidence': {'line': raw['line'], 'lexiconId': r[31],
                         'rowSha256': hashlib.sha256(raw['csv'].encode('utf-8')).hexdigest()}}


def compatible(tags, source):
    """UniDic categories and JMdict classes differ; admit explicit mappings only."""
    tags = set(tags)
    pos, ctype = source['pos'], source['conjugationType']
    head = pos[0]
    if head == '名詞':
        return bool(tags & {'n', 'n-adv', 'n-t', 'adj-no', 'num'}) or (
            pos[2] == 'サ変可能' and bool(tags & {'vs', 'vs-i', 'vs-s'})) or (
            pos[2] == '形状詞可能' and 'adj-na' in tags)
    if head == '動詞':
        if ctype.startswith(('上一段', '下一段')):
            return bool(tags & {'v1', 'v1-s'})
        if ctype.startswith('五段-'):
            endings = {'カ行': {'v5k', 'v5k-s'}, 'ガ行': {'v5g'}, 'サ行': {'v5s'},
                       'タ行': {'v5t'}, 'ナ行': {'v5n'}, 'バ行': {'v5b'}, 'マ行': {'v5m'},
                       'ラ行': {'v5r', 'v5r-i', 'v5aru'}, 'ワア行': {'v5u', 'v5u-s'}}
            return bool(tags & endings.get(ctype.removeprefix('五段-'), set()))
        if ctype.startswith('カ行変格'):
            return 'vk' in tags
        if ctype.startswith('サ行変格'):
            return bool(tags & {'vs-i', 'vs-s', 'vs-c'})
        if ctype.startswith('ザ行変格'):
            return 'vz' in tags
        return False
    mapping = {'代名詞': {'pn'}, '形容詞': {'adj-i', 'adj-ix'},
               '形状詞': {'adj-na', 'adj-t', 'adj-nari'}, '副詞': {'adv', 'adv-to'},
               '連体詞': {'adj-pn', 'adj-f'}, '接続詞': {'conj'}, '感動詞': {'int'},
               '接頭辞': {'pref', 'n-pref'}, '接尾辞': {'suf', 'n-suf', 'ctr'},
               '助詞': {'prt'}, '助動詞': {'aux', 'aux-v', 'aux-adj'}}
    return bool(tags & mapping.get(head, set()))


def read(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= MAX_BYTES,
            'invalid pitch accent input file')
    return json.loads(path.read_text(encoding='utf-8'))


def load_source():
    lock = read(LOCK)
    require(lock['id'] == 'unidic-cwj-202512' and lock['version'] == '2025.12'
            and lock['license'] == 'BSD-3-Clause' and lock['scope'] == sorted(LEVELS),
            'unsupported pitch accent source lock')
    require(hashlib.sha256(DATA.read_bytes()).hexdigest() == lock['excerptSha256'],
            'UniDic excerpt fingerprint changed')
    rows = read(DATA)
    require(isinstance(rows, list) and len(rows) == lock['excerptRows'] and len(rows) <= 100000,
            'invalid UniDic excerpt size')
    index = defaultdict(list)
    previous = 0
    for raw in rows:
        require(raw['line'] > previous and raw['line'] <= lock['lexiconRows'],
                'duplicate or unordered UniDic source line')
        previous = raw['line']
        record = source_record(raw)
        require(record is not None, 'ineligible record in pinned UniDic excerpt')
        index[record['form'], record['reading']].append(record)
    return lock, index


def match_entry(entry, index):
    if not target_entry(entry):
        return None
    actual = set(entry['forms'] or entry['readings'])
    patterns = []
    for pair in sorted(entry['pairs'], key=lambda p: (p['form'], p['reading'])):
        if pair['form'] not in actual:
            continue
        grouped = {}
        for source in index.get((pair['form'], kana(pair['reading'])), []):
            senses = [s['id'] for s in entry['senses']
                      if any(g['text'].strip() for g in s['glosses'])
                      and (pair['form'], pair['reading']) in ja.sense_pairs(entry, s)
                      and compatible(ja.effective_pos(entry, s), source)]
            if not senses:
                continue
            pattern = {**pair, 'senseIds': senses,
                       **{k: source[k] for k in ('pronunciation', 'morae', 'accentTypes',
                           'pos', 'conjugationType', 'lemma', 'lemmaId', 'accentConnection')}}
            key = canonical(pattern)
            if key not in grouped:
                grouped[key] = {**pattern, 'sourceRows': []}
            grouped[key]['sourceRows'].append(source['evidence'])
        patterns.extend(grouped[key] for key in sorted(grouped))
    if not patterns:
        return None
    require(len(patterns) <= 200, 'too many pitch accent candidates for one entry')
    return {'id': entry['id'], 'targetHash': digest(target_projection(entry)), 'patterns': patterns}


def collect(root, index):
    records = []
    targets = 0
    for path in sorted((Path(root) / 'entries').glob('*.json')):
        for entry in read(path):
            targets += int(target_entry(entry))
            record = match_entry(entry, index)
            if record:
                records.append(record)
    return sorted(records, key=lambda r: r['id']), targets


def write_layer(root):
    root = Path(root)
    lock, index = load_source()
    records, targets = collect(root, index)
    if not targets:
        return {}
    require(targets <= MAX_ENTRIES, 'pitch accent scope exceeds limit')
    for filename, value in ((FILES[0], records), (FILES[1], [lock])):
        dest = root / filename
        require(not dest.exists() and not dest.is_symlink(), 'pitch destination already exists')
        raw = canonical(value) + b'\n'
        require(len(raw) <= MAX_BYTES, 'pitch accent sidecar exceeds budget')
        dest.write_bytes(raw)
    return {'pitchAccent': SCHEMA, 'pitchAccentEntryCount': len(records),
            'pitchAccentPatternCount': sum(len(r['patterns']) for r in records),
            'pitchAccentTargetCount': targets}


def validate_capability(manifest):
    if not any(k in manifest for k in FIELDS):
        return False
    require(all(k in manifest and type(manifest[k]) is int for k in FIELDS)
            and manifest['pitchAccent'] == SCHEMA
            and 0 <= manifest['pitchAccentEntryCount'] <= manifest['pitchAccentTargetCount'] <= MAX_ENTRIES
            and manifest['pitchAccentTargetCount'] <= manifest['entries']
            and manifest['pitchAccentEntryCount'] <= manifest['pitchAccentPatternCount'] <= 200 * MAX_ENTRIES
            and (manifest['pitchAccentEntryCount'] == 0) == (manifest['pitchAccentPatternCount'] == 0),
            'invalid pitch accent capability')
    return True


def validate_layer(root, manifest):
    root = Path(root)
    if not validate_capability(manifest):
        require(all(not (root / f).exists() for f in FILES), 'undeclared pitch accent sidecar')
        return {'entry': 0, 'pattern': 0, 'target': 0}
    lock, index = load_source()
    require(read(root / FILES[1]) == [lock], 'pitch source attribution differs from pinned source')
    records, targets = collect(root, index)
    require(read(root / FILES[0]) == records, 'pitch accent data differs from exact source matches')
    counts = {'entry': len(records), 'pattern': sum(len(r['patterns']) for r in records), 'target': targets}
    require(all(counts[k] == manifest['pitchAccent' + k.title() + 'Count'] for k in counts),
            'pitch accent manifest counts differ')
    return counts
