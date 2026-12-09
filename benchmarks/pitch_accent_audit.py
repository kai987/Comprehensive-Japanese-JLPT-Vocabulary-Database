"""Independent reconstruction of the optional UniDic pitch-accent layer.

No production matcher, source parser, target projection, or hash helper is used.
Both complete coverage and every published value are checked against the pinned
unchanged source excerpt and actual core entries before comparison exclusions.
"""
import csv
import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAPABILITIES = ('pitchAccent', 'pitchAccentEntryCount', 'pitchAccentPatternCount', 'pitchAccentTargetCount')
FILENAMES = ('pitch-accent.json', 'pitch-accent-sources.json')


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def digest(value):
    return hashlib.sha256(encode(value)).hexdigest()


def require(value, message):
    if not value:
        raise ValueError(message)


def file_info(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink(), 'invalid pitch audit file')
    data = path.read_bytes()
    return {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}


def read(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 16 * 1024 * 1024,
            'invalid pitch audit JSON')
    return json.loads(path.read_text(encoding='utf-8'))


def kana(text):
    return unicodedata.normalize('NFC', text).translate({i: i + 96 for i in range(0x3041, 0x3097)})


def moras(text):
    require(re.fullmatch('[ァ-ヺー]+', text) is not None, 'non-kana pronunciation')
    found = re.findall('[ァ-ヺー][ァィゥェォャュョヮ]?', text)
    require(''.join(found) == text and len(found) <= 40 and
            all(token[0] not in 'ァィゥェォャュョヮ' and
                not (len(token) > 1 and token[0] in 'ッンー') for token in found),
            'invalid mora sequence')
    return found


def pos_matches(tags, columns):
    tags = set(tags)
    category, subclass, inflection = columns[4], columns[6], columns[8]
    if category == '名詞':
        return bool(tags.intersection(('n', 'n-adv', 'n-t', 'adj-no', 'num'))) or (
            subclass == 'サ変可能' and bool(tags.intersection(('vs', 'vs-i', 'vs-s')))) or (
            subclass == '形状詞可能' and 'adj-na' in tags)
    if category == '動詞':
        if re.match('(?:上|下)一段', inflection):
            return bool(tags.intersection(('v1', 'v1-s')))
        classes = {'カ': ('v5k', 'v5k-s'), 'ガ': ('v5g',), 'サ': ('v5s',),
                   'タ': ('v5t',), 'ナ': ('v5n',), 'バ': ('v5b',), 'マ': ('v5m',),
                   'ラ': ('v5r', 'v5r-i', 'v5aru'), 'ワア': ('v5u', 'v5u-s')}
        for key, values in classes.items():
            if inflection == f'五段-{key}行':
                return bool(tags.intersection(values))
        for key, values in {'カ行変格': ('vk',), 'サ行変格': ('vs-i', 'vs-s', 'vs-c'), 'ザ行変格': ('vz',)}.items():
            if inflection.startswith(key):
                return bool(tags.intersection(values))
        return False
    mapped = {'代名詞': ('pn',), '形容詞': ('adj-i', 'adj-ix'), '形状詞': ('adj-na', 'adj-t', 'adj-nari'),
              '副詞': ('adv', 'adv-to'), '連体詞': ('adj-pn', 'adj-f'), '接続詞': ('conj',),
              '感動詞': ('int',), '接頭辞': ('pref', 'n-pref'), '接尾辞': ('suf', 'n-suf', 'ctr'),
              '助詞': ('prt',), '助動詞': ('aux', 'aux-v', 'aux-adj')}
    return bool(tags.intersection(mapped.get(category, ())))


def reconstruct(entry, by_pair):
    senses, inherited = [], []
    for sense in entry['senses']:
        inherited = sense['pos'] or inherited
        if any(gloss['text'].strip() for gloss in sense['glosses']):
            senses.append({'id': sense['id'], 'pos': inherited, 'restrictions': sense['restrictions']})
    projection = {'id': entry['id'], 'forms': entry['forms'], 'readings': entry['readings'],
                  'pairs': sorted(entry['pairs'], key=lambda p: (p['form'], p['reading'])),
                  'levels': sorted({r['level'] for r in entry.get('levels', [])}), 'senses': senses}
    patterns = []
    for pair in projection['pairs']:
        if pair['form'] not in (entry['forms'] or entry['readings']):
            continue
        grouped = {}
        for raw, c, mora in by_pair.get((pair['form'], kana(pair['reading'])), ()):
            ids = []
            for sense in senses:
                restricted = False
                for kind, field in (('stagk', 'form'), ('stagr', 'reading')):
                    values = {r['value'] for r in sense['restrictions'] if r['type'] == kind}
                    if values and pair[field] not in values:
                        restricted = True
                if not restricted and pos_matches(sense['pos'], c):
                    ids.append(sense['id'])
            if not ids:
                continue
            pattern = {'form': pair['form'], 'reading': pair['reading'], 'senseIds': ids,
                       'pronunciation': c[15], 'morae': mora, 'accentTypes': [int(s) for s in c[28].split(',')],
                       'pos': c[4:8], 'conjugationType': c[8], 'lemma': c[11], 'lemmaId': c[32],
                       'accentConnection': c[29]}
            key = encode(pattern)
            grouped.setdefault(key, {**pattern, 'sourceRows': []})['sourceRows'].append({
                'line': raw['line'], 'lexiconId': c[31],
                'rowSha256': hashlib.sha256(raw['csv'].encode('utf-8')).hexdigest()})
        patterns.extend(grouped[k] for k in sorted(grouped))
    return {'id': entry['id'], 'targetHash': digest(projection), 'patterns': patterns} if patterns else None


def audit(root, manifest, files, *, source_path=None, excerpt_path=None):
    root = Path(root)
    version = manifest['version']
    declared = [version + '/' + name for name in FILENAMES]
    if not any(k in manifest for k in CAPABILITIES):
        require(not any(p in files for p in declared), 'undeclared pitch files')
        return {'files': [], 'file_count': 0, 'counts': {}}
    require(all(type(manifest.get(k)) is int for k in CAPABILITIES) and manifest['pitchAccent'] == 1,
            'invalid pitch capability declaration')
    source_path = Path(source_path or ROOT / 'scripts/pitch-accent-source.json')
    excerpt_path = Path(excerpt_path or ROOT / 'scripts/pitch-accent-unidic.json')
    lock = read(source_path)
    require(lock['id'] == 'unidic-cwj-202512' and lock['version'] == '2025.12' and
            lock['license'] == 'BSD-3-Clause' and lock['scope'] == ['N1', 'N2', 'N3', 'N4', 'N5'] and
            lock['lexiconSha256'] == 'bd00a695ba897a3250965257341e1929ae062dfa2e63b223a05bcc02f22e74a2' and
            lock['lexiconRows'] == 1027505 and lock['lexiconBytes'] == 275464163 and
            lock['excerptSha256'] == file_info(excerpt_path)['sha256'], 'pitch source lock mismatch')
    raw_rows = read(excerpt_path)
    require(len(raw_rows) == lock['excerptRows'], 'pitch excerpt length mismatch')
    by_pair = defaultdict(list)
    previous = 0
    for row in raw_rows:
        require(set(row) == {'line', 'csv'} and type(row['line']) is int and
                previous < row['line'] <= lock['lexiconRows'], 'pitch source line order')
        previous = row['line']
        c = next(csv.reader([row['csv']]))
        require(len(c) == 33 and c[0] == c[12] == c[14] and c[13] == c[15] and c[24] == c[25]
                and c[9] in ('*', '終止形-一般') and c[30] == '*' and c[5] != '固有名詞'
                and c[4] not in ('補助記号', '記号', '空白') and c[18] in ('*', '基本形')
                and c[20] in ('*', '基本形') and re.fullmatch(r'\d+(,\d+)*', c[28]) is not None,
                'non-dictionary form or unsupported accent source')
        mora = moras(c[15]); accents = [int(s) for s in c[28].split(',')]
        require(len(mora) == len(moras(c[25])) and max(accents) <= len(mora) and
                len(set(accents)) == len(accents), 'invalid source mora/nucleus')
        by_pair[c[14], c[25]].append((row, c, mora))
    expected = []
    dependencies = {}
    coverage = {level: {'entries': 0, 'matchedEntries': 0, 'actualPairs': 0, 'matchedPairs': 0,
                        'patterns': 0, 'multipleAccentEntries': 0, 'unmatchedIds': []} for level in ('N1', 'N2', 'N3', 'N4', 'N5')}
    targets = 0
    seen = set()
    for relative in sorted(k for k in files if k.startswith(version + '/entries/')):
        proof = file_info(root / relative)
        require(proof == files[relative], 'pitch core dependency fingerprint mismatch')
        dependencies[relative] = proof
        for entry in read(root / relative):
            require(entry['id'] not in seen, 'duplicate core entry')
            seen.add(entry['id'])
            levels = {r['level'] for r in entry.get('levels', [])} & {'N1', 'N2', 'N3', 'N4', 'N5'}
            if not levels:
                continue
            targets += 1
            record = reconstruct(entry, by_pair)
            if record:
                expected.append(record)
            actual = {(p['form'], p['reading']) for p in entry['pairs'] if p['form'] in (entry['forms'] or entry['readings'])}
            matched = {(p['form'], p['reading']) for p in record['patterns']} if record else set()
            for level in levels:
                stats = coverage[level]
                stats['entries'] += 1; stats['actualPairs'] += len(actual); stats['matchedPairs'] += len(matched)
                stats['matchedEntries'] += bool(record)
                stats['patterns'] += len(record['patterns']) if record else 0
                stats['multipleAccentEntries'] += bool(record and any(len(p['accentTypes']) > 1 for p in record['patterns']))
                if not record:
                    stats['unmatchedIds'].append(entry['id'])
    require(len(seen) == manifest['entries'], 'incomplete core audit scope')
    expected.sort(key=lambda row: row['id'])
    proofs = {}
    for relative, value in zip(declared, (expected, [lock])):
        require(relative in files, 'missing declared pitch file')
        proofs[relative] = file_info(root / relative)
        require(proofs[relative] == files[relative] and (root / relative).read_bytes() == encode(value) + b'\n',
                'pitch output differs from independently reconstructed exact source matches')
    counts = {'entry': len(expected), 'pattern': sum(len(r['patterns']) for r in expected), 'target': targets}
    require(all(manifest['pitchAccent' + key.title() + 'Count'] == value for key, value in counts.items()),
            'pitch counts differ from complete source matching')
    for stats in coverage.values():
        stats['unmatchedIds'].sort()
        stats['entryCoveragePercent'] = round(100 * stats['matchedEntries'] / stats['entries'], 4) if stats['entries'] else None
    return {'files': declared, 'file_count': 2, 'files_sha256': digest(proofs), 'counts': counts,
            'coverage': coverage, 'source': file_info(source_path), 'excerpt': file_info(excerpt_path),
            'dependency_file_count': len(dependencies), 'dependency_files_sha256': digest(dependencies),
            'humanSemanticReview': False, 'scope': 'Exact actual spelling/reading plus inherited, pair-restricted POS and verb class; dictionary forms only; alternative source records retained.'}
