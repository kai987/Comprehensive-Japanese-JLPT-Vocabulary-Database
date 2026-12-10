"""Independent proof for the complete Japanese public-catalog extension.

Production source adapters authenticate pinned archives, and validate_layer is
used only for structural validation. Source selection, scope, whole-gloss
evidence, target fingerprints and editorial authorization are checked here
without calling production matching, projection or editorial helpers.
"""

import hashlib
import json
import math
import re
import time
import unicodedata
from collections import Counter, defaultdict
from datetime import date
from functools import lru_cache
from pathlib import Path

from scripts.japanese_layer import validate_layer
from scripts.japanese_sources import load_lock, load_sources


EDITORIAL = Path(__file__).resolve().parents[1] / 'scripts/japanese-supplements.json'
CAPABILITIES = (
    'japaneseIndex', 'japaneseBucketCount', 'japaneseEntryCount',
    'japaneseDefinitionCount', 'japaneseCandidateCount',
    'japaneseSupplementCount', 'japaneseReviewedCount',
)
SURROGATE_ESCAPE = re.compile(r'\\u[dD][89a-fA-F][0-9a-fA-F]{2}')
_encode_json = json.JSONEncoder(ensure_ascii=False, sort_keys=True,
                               separators=(',', ':'), allow_nan=False).encode
_NO_EXPECTED_PROOF = object()
PROFILE_PHASES = (
    'input_file_proof', 'structural_validation', 'source_loading', 'source_index',
    'editorial_loading', 'sidecar_reads', 'core_reads', 'core_reconstruction',
    'provenance', 'orchestration',
)
PROFILE_COUNTERS = (
    'core_entries', 'core_senses', 'source_records', 'core_files_read',
    'japanese_buckets', 'source_pos_computations', 'source_english_computations',
    'target_projection_computations', 'target_english_computations',
)
PROJECT_CREDIT = {
    'id': 'jmdict_ja_supplement', 'name': 'Project-authored Japanese explanations',
    'version': '1', 'url': 'https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database',
    'license': 'CC BY-SA 4.0', 'licenseUrl': 'https://creativecommons.org/licenses/by-sa/4.0/',
    'licenseText': 'Project-authored explanations derived from JMdict sense context are distributed under CC BY-SA 4.0. JMdict is copyright EDRDG; attribution and the share-alike terms apply.',
    'attribution': 'JMdict © EDRDG (https://www.edrdg.org/); Japanese wording authored for this project, with method and human-review status recorded separately.',
    'modifications': 'Original Japanese explanations and examples, not quotations from a Japanese monolingual dictionary. AI-assisted records remain unreviewed until an identified human reviews them.',
}


class _Profile:
    """A disjoint measured wall-clock interval for one requested audit.

    Switch phases at file/shard boundaries, not inside per-entry helpers. The
    final dictionary is diagnostic only: it is never part of a canonical proof
    or reused by another audit. Failed audits leave the caller's dictionary
    empty, rather than retaining a previous successful measurement.

    The interval begins at the initialization clock sample and ends after proof
    and counter assembly. Final output-dictionary assignment and return-time
    cleanup remain in the caller's outer worker wall time, outside this profile.
    """

    def __init__(self, output):
        if not isinstance(output, dict):
            raise TypeError('Japanese audit profile must be a dictionary or None')
        output.clear()
        self.output = output
        self.phases = dict.fromkeys(PROFILE_PHASES, 0.0)
        self.counters = dict.fromkeys(PROFILE_COUNTERS, 0)
        self.started = self.previous = time.perf_counter()
        self.current = 'input_file_proof'

    def phase(self, name):
        now = time.perf_counter()
        self.phases[self.current] += now - self.previous
        self.previous, self.current = now, name

    def finish(self):
        self.phase('orchestration')
        self.output.update(schema=1, phases_seconds=self.phases,
                           counters=self.counters,
                           total_seconds=self.previous - self.started)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def encode(value):
    return _encode_json(value).encode('utf-8')


def digest(value):
    return hashlib.sha256(encode(value)).hexdigest()


def same(left, right):
    # A resealed true/1.0 substitution must not equal an integer field.
    return encode(left) == encode(right)


def read(path, *, expected=_NO_EXPECTED_PROOF):
    require(path.is_file() and not path.is_symlink(), f'invalid audit input file: {path}')
    if expected is _NO_EXPECTED_PROOF:
        raw = path.read_text(encoding='utf-8')
    else:
        # Parse exactly the bytes authenticated in this audit. Retain no file
        # contents or verification results for another shard or audit call.
        data = path.read_bytes()
        proof = {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
        require(same(proof, expected), 'Japanese audit core bytes differ from sealed inventory')
        raw = data.decode('utf-8')
        # Match read_text's universal-newline handling, including diagnostics
        # for malformed JSON. A UTF-8 BOM remains visible to the strict parser.
        if '\r' in raw:
            raw = raw.replace('\r\n', '\n').replace('\r', '\n')
    value = json.loads(raw, parse_constant=_nonfinite, parse_float=_finite_float)
    # UTF-8 decoding already rejects raw surrogate bytes. Only JSON escapes
    # can introduce them, including in an otherwise unused target projection.
    # Avoid walking every valid tree when no such escape can be present.
    if SURROGATE_ESCAPE.search(raw):
        _validate_utf8_strings(value)
    return value


def _validate_utf8_strings(value):
    pending = [value]
    while pending:
        item = pending.pop()
        if isinstance(item, str):
            item.encode('utf-8')
        elif isinstance(item, dict):
            pending.extend(item.keys())
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)


def _nonfinite(value):
    raise ValueError(f'non-finite JSON number in Japanese audit input: {value}')


def _finite_float(value):
    parsed = float(value)
    require(math.isfinite(parsed), 'non-finite JSON number in Japanese audit input')
    return parsed


def _file_proof(path):
    require(path.is_file() and not path.is_symlink(), f'invalid audit input file: {path}')
    checksum = hashlib.sha256()
    length = 0
    with path.open('rb') as stream:
        for data in iter(lambda: stream.read(1024 * 1024), b''):
            checksum.update(data)
            length += len(data)
    return {'bytes': length, 'sha256': checksum.hexdigest()}


@lru_cache(maxsize=200000)
def lexical_key(value):
    text = unicodedata.normalize('NFKC', value.strip())
    return ''.join(chr(ord(char) - 96) if 0x30A1 <= ord(char) <= 0x30F6
                   else char for char in text)


def whole_gloss(value):
    return ' '.join(unicodedata.normalize('NFKC', value).casefold().split())


def _pairs(value):
    require(isinstance(value, list), 'Japanese audit pairs must be an array')
    require(all(isinstance(pair, dict) and set(pair) == {'form', 'reading'}
                and all(isinstance(pair[key], str) and pair[key].strip()
                        for key in ('form', 'reading')) for pair in value),
            'Japanese audit pair fields are invalid')
    return {(pair['form'], pair['reading']) for pair in value}


def _pair_json(value):
    return [{'form': form, 'reading': reading} for form, reading in sorted(value)]


def _classes(tags):
    result = set()
    for tag in tags:
        tag = tag.strip('&;')
        if tag in {'n', 'n-adv', 'n-t', 'n-pref', 'n-suf', 'n-pr'}:
            result.add('n')
        if re.match(r'^v[1245]', tag) or tag in {'vk', 'vn', 'vr', 'vs', 'vs-c', 'vs-i', 'vs-s', 'vz'}:
            result.add('v')
        if tag.startswith('adj-'):
            result.add('a')
        if tag in {'adv', 'adv-to'}:
            result.add('r')
    return result


def _contexts(entry):
    actual = _pairs(entry['pairs'])
    fixed = {'id': entry['id'], 'forms': entry['forms'], 'readings': entry['readings'],
             'pairs': actual}
    contexts = {}
    inherited, classes = [], set()
    scopes = {(frozenset(), frozenset()): actual}
    for sense in entry['senses']:
        number = sense['id']
        require(type(number) is int and number > 0 and number not in contexts,
                'Japanese audit target sense identity is invalid')
        if sense.get('pos'):
            if sense['pos'] != inherited:
                classes = _classes(sense['pos'])
            inherited = sense['pos']
        restrictions = sense.get('restrictions', [])
        require(isinstance(restrictions, list) and all(
            isinstance(item, dict) and set(item) == {'type', 'value'}
            and item['type'] in {'stagk', 'stagr'} and isinstance(item['value'], str)
            and item['value'] for item in restrictions), 'Japanese audit target restrictions are invalid')
        forms = {item['value'] for item in restrictions if item['type'] == 'stagk'}
        readings = {item['value'] for item in restrictions if item['type'] == 'stagr'}
        scope = (frozenset(forms), frozenset(readings))
        if scope not in scopes:
            scopes[scope] = {(form, reading) for form, reading in actual
                            if (not forms or form in forms) and (not readings or reading in readings)}
        # The eager projection and English set used to touch every gloss, even
        # for a sense with no source match. Keep those checks here: deferring a
        # projection must not hide missing fields or invalid English text.
        # Non-English text and notes keep their previous finite-JSON semantics;
        # read() separately rejects non-finite numbers and invalid UTF-8 strings.
        glosses = sense['glosses']
        for gloss in glosses:
            language, text = gloss['lang'], gloss['text']
            gloss.get('kind')
            if language == 'eng':
                text.strip()
        notes = sense.get('notes', [])
        contexts[number] = {
            'pairs': scopes[scope], 'pos': classes, 'fixed': fixed,
            'sense': number, 'glosses': glosses, 'inherited_pos': inherited,
            'restrictions': restrictions, 'notes': notes,
        }
    return actual, contexts


def _target_hash(context):
    # Scope and field validity are checked for every sense. Construct the exact
    # independent projection only for a candidate/editorial fingerprint, once
    # per sense. The fixed entry fields and sorted pairs are shared only among
    # contexts created from this entry, never retained across audit calls.
    if 'hash' not in context:
        fixed = context['fixed']
        if 'projection' not in fixed:
            fixed['projection'] = {
                'id': fixed['id'], 'forms': fixed['forms'],
                'readings': fixed['readings'], 'pairs': _pair_json(fixed['pairs']),
            }
        projection = {
            **fixed['projection'],
            'sense': {
                'id': context['sense'],
                'glosses': [{'lang': gloss['lang'], 'text': gloss['text'],
                             'kind': gloss.get('kind')} for gloss in context['glosses']],
                'pos': list(context['inherited_pos']),
                'restrictions': context['restrictions'], 'notes': context['notes'],
            },
        }
        context['hash'] = digest(projection)
    return context['hash']


def _target_english(context):
    if 'english' not in context:
        context['english'] = {
            whole_gloss(gloss['text']) for gloss in context['glosses']
            if gloss['lang'] == 'eng' and gloss['text'].strip()
        }
    return context['english']


def _source_english_values(glosses):
    # Normalize and deduplicate every original gloss, but retain only a compact
    # immutable tuple for this audit's source cache. Prefer an already-normalized
    # original string even if an earlier variant normalized to the same value.
    # Source strings are immutable; neither they nor their record are modified.
    values = {}
    for text in glosses:
        if text.strip():
            normalized = whole_gloss(text)
            if normalized == text:
                values[normalized] = text
            else:
                values.setdefault(normalized, normalized)
    return tuple(values.values())


def _source_catalog(records, *, source_pos=None):
    sources, pairs = {}, defaultdict(set)
    # At most 15 nonempty POS subsets exist. Reuse these immutable values within
    # this catalog, without adding derived fields to authenticated source rows.
    pos_values = {}
    proof = hashlib.sha256()
    for row in sorted(records, key=lambda r: (r['source'], r['sourceEntry'], r['sourceSense'])):
        key = f'{row["source"]}:{row["sourceEntry"]}:{row["sourceSense"]}'
        require(key not in sources, 'Japanese audit duplicate original source identity')
        require(row['sourceHash'] == digest({k: v for k, v in row.items() if k != 'sourceHash'}),
                'Japanese audit original source fingerprint mismatch')
        pos = frozenset(row['pos'])
        require(pos and pos <= {'n', 'v', 'a', 'r'},
                'Japanese audit original source POS is invalid')
        if source_pos is not None:
            source_pos[key] = pos_values.setdefault(pos, pos)
        sources[key] = row
        for form, reading in _pairs(row['pairs']):
            pairs[(lexical_key(form), lexical_key(reading))].add(key)
        proof.update(encode(row))
        proof.update(b'\n')
    return sources, pairs, proof.hexdigest()


def _expected_references(actual_pairs, contexts, sources, source_index, *,
                         source_pos=None, source_english=None):
    matched = defaultdict(set)
    for form, reading in actual_pairs:
        for key in source_index.get((lexical_key(form), lexical_key(reading)), ()):
            matched[key].add((form, reading))
    expected = {}
    for key, original_pairs in matched.items():
        source = sources[key]
        pos = source_pos[key] if source_pos is not None else set(source['pos'])
        eligible = {number: context for number, context in contexts.items()
                    if pos & context['pos']
                    and original_pairs & context['pairs']}
        scope = set()
        for context in eligible.values():
            scope.update(original_pairs & context['pairs'])
        if not scope:
            continue
        row = {field: source[field] for field in (
            'source', 'sourceEntry', 'sourceSense', 'sourceHash', 'text', 'examples')}
        row.update(key=key, pairs=_pair_json(scope), status='reference',
                   method='exact_pair_pos', reviewStatus='unreviewed')
        if source_english is not None and key in source_english:
            english = source_english[key]
        else:
            english = _source_english_values(source['englishGlosses'])
            if source_english is not None:
                source_english[key] = english
        candidates = []
        if english:
            for number, context in sorted(eligible.items()):
                shared = _target_english(context).intersection(english)
                if shared and scope <= context['pairs']:
                    candidates.append({'sense': number, 'sharedGlosses': sorted(shared),
                                       'targetHash': _target_hash(context)})
        if candidates:
            row.update(status='candidate', method='english_gloss_overlap', candidates=candidates)
        expected[key] = row
    return expected


def _editorial_registry():
    original = read(EDITORIAL)
    require(isinstance(original, list), 'Japanese editorial registry must be an array')
    by_entry = defaultdict(list)
    seen = set()
    for item in original:
        require(isinstance(item, dict), 'Japanese editorial registry contains an invalid row')
        row = dict(item)
        alignment = 'key' in row
        required = {'id', 'sense', 'targetHash'} | ({'key', 'sourceHash'} if alignment else {'text'})
        permitted = required | {'method', 'reviewStatus', 'reviewer', 'reviewDate'}
        if not alignment:
            permitted.add('examples')
        require(required <= row.keys() <= permitted, 'Japanese editorial registry fields are invalid')
        require(type(row['id']) is int and row['id'] > 0
                and type(row['sense']) is int and row['sense'] > 0
                and isinstance(row['targetHash'], str)
                and re.fullmatch(r'[0-9a-f]{64}', row['targetHash']),
                'Japanese editorial registry target is invalid')
        row.setdefault('method', 'human' if alignment else 'ai_assisted')
        row.setdefault('reviewStatus', 'unreviewed')
        require(row['reviewStatus'] in {'reviewed', 'unreviewed'}, 'Japanese editorial review status is invalid')
        if row['reviewStatus'] == 'reviewed':
            require(isinstance(row.get('reviewer'), str) and row['reviewer'].strip()
                    and isinstance(row.get('reviewDate'), str), 'Japanese editorial human review is missing')
            require(date.fromisoformat(row['reviewDate']).isoformat() == row['reviewDate'],
                    'Japanese editorial review date is invalid')
        else:
            require(not ({'reviewer', 'reviewDate'} & row.keys()),
                    'Japanese unreviewed registry row claims a human review')
        if alignment:
            require(row['method'] == 'human' and row['reviewStatus'] == 'reviewed'
                    and isinstance(row['key'], str) and row['key']
                    and isinstance(row['sourceHash'], str)
                    and re.fullmatch(r'[0-9a-f]{64}', row['sourceHash']),
                    'Japanese alignment is not an authorized human review')
            key = row['key']
        else:
            row.setdefault('examples', [])
            require(row['method'] in {'human', 'ai_assisted'}
                    and isinstance(row['text'], str) and row['text'].strip()
                    and isinstance(row['examples'], list)
                    and all(isinstance(text, str) and text.strip() for text in row['examples']),
                    'Japanese supplement registry text or method is invalid')
            key = f'jmdict_ja_supplement:{row["id"]}:{row["sense"]}'
        require((row['id'], key) not in seen, 'duplicate Japanese editorial registry identity')
        seen.add((row['id'], key))
        by_entry[row['id']].append(row)
    return by_entry, _file_proof(EDITORIAL)


def _authorize_editorial(expected, edits, contexts, sources, *, source_pos=None):
    for edit in edits:
        context = contexts.get(edit['sense'])
        require(context is not None and edit['targetHash'] == _target_hash(context),
                'Japanese editorial registry target fingerprint changed')
        require(context['pairs'], 'Japanese editorial target has no permitted pair')
        if 'key' in edit:
            key = edit['key']
            require(key in expected and expected[key]['sourceHash'] == edit['sourceHash'],
                    'Japanese reviewed source is missing or its fingerprint changed')
            pos = source_pos[key] if source_pos is not None else set(sources[key]['pos'])
            require(_pairs(expected[key]['pairs']) <= context['pairs']
                    and pos & context['pos'],
                    'Japanese reviewed scope or POS violates the authorized target')
            row = {field: value for field, value in expected[key].items() if field != 'candidates'}
            row.update(status='reviewed', method='human', sense=edit['sense'],
                       targetHash=edit['targetHash'])
        else:
            key = f'jmdict_ja_supplement:{edit["id"]}:{edit["sense"]}'
            source = {
                'source': 'jmdict_ja_supplement', 'sourceEntry': str(edit['id']),
                'sourceSense': str(edit['sense']), 'targetHash': edit['targetHash'],
                'text': edit['text'], 'examples': edit['examples'], 'method': edit['method'],
            }
            row = dict(source)
            row.update(key=key, sourceHash=digest(source), pairs=_pair_json(context['pairs']),
                       status='supplement', sense=edit['sense'])
        row['reviewStatus'] = edit['reviewStatus']
        for field in ('reviewer', 'reviewDate'):
            if field in edit:
                row[field] = edit[field]
        expected[key] = row


def audit(root, manifest, files, source_dir, *, profile=None):
    """Return proved version-prefixed files, counts and pinned-source digests.

    When supplied, ``profile`` receives a separate schema-1 diagnostic after a
    successful audit. Its phases partition the interval from the profile's
    initialization clock sample through proof/counter assembly at shard/file
    boundaries. Final diagnostic assignment and return-time cleanup are counted
    only by the outer worker wall timer. All structural and independent checks
    remain active; no cached verification result or timer is used when profiling
    is disabled. Source
    POS/English derivations live only in this call, and never modify the pinned
    source records. The returned canonical proof is independent of profiling.
    """
    measurement = _Profile(profile) if profile is not None else None
    root = Path(root)
    version = manifest['version']
    require(isinstance(version, str) and re.fullmatch(r'[0-9a-f]{20}', version),
            'invalid Japanese audit version directory')
    prefix = version + '/japanese/'
    present = {path for path in files if path.startswith(prefix)}
    if 'japaneseIndex' not in manifest:
        require(not present and not any(field in manifest for field in CAPABILITIES),
                'unregistered Japanese catalog extension')
        require(not (root / version / 'japanese').exists(), 'undeclared Japanese files on disk')
        if measurement:
            measurement.finish()
        return {'files': [], 'file_count': 0, 'counts': {}, 'raw_source_provenance_sha256': None}
    expected_files = {prefix + 'index.json', prefix + 'sources.json'} | {
        prefix + f'entries/{bucket}.json' for bucket in range(256)}
    require(present == expected_files, 'unregistered, missing or extra Japanese files')
    base = root / version
    require(base.is_dir() and not base.is_symlink(), 'invalid Japanese audit version directory')
    disk_files = set()
    for path in (base / 'japanese').rglob('*'):
        require(not path.is_symlink(), 'symlink in Japanese audit extension')
        if path.is_file():
            disk_files.add(path.relative_to(root).as_posix())
    require(disk_files == expected_files, 'unregistered, missing or extra Japanese files on disk')
    verified_files = {}
    for relative in sorted(expected_files):
        proof = _file_proof(root / relative)
        require(same(proof, files[relative]), 'Japanese bytes differ from sealed inventory: ' + relative)
        verified_files[relative] = proof
    if measurement:
        measurement.phase('structural_validation')
    structural_counts = validate_layer(base, manifest)
    if measurement:
        measurement.phase('source_loading')
    records, credits = load_sources(source_dir)
    if measurement:
        measurement.phase('sidecar_reads')
    expected_credits = sorted([*credits, dict(PROJECT_CREDIT)], key=lambda row: row['id'])
    require(same(read(base / 'japanese/sources.json'), expected_credits),
            'Japanese credits or complete license text differ from original source bundle')
    if measurement:
        measurement.phase('source_index')
    source_pos, source_english = {}, {}
    sources, source_index, records_digest = _source_catalog(records, source_pos=source_pos)
    if measurement:
        measurement.phase('editorial_loading')
    editorial, editorial_proof = _editorial_registry()
    pending_editorial = set(editorial)
    if measurement:
        measurement.phase('orchestration')
    core_paths = defaultdict(list)
    for relative in files:
        if relative.startswith(version + '/entries/'):
            match = re.fullmatch(re.escape(version) + r'/entries/(\d+)\.json', relative)
            require(match is not None and 0 <= int(match[1]) < 1024,
                    'Japanese audit invalid public core bucket path')
            core_paths[int(match[1]) % 256].append((int(match[1]), relative))
    counts = Counter(entry=0, definition=0, candidate=0, supplement=0, reviewed=0)
    core_entries = 0
    core_senses = target_projections = target_english = 0
    for bucket in range(256):
        if measurement:
            measurement.phase('sidecar_reads')
        published = {row['id']: row['definitions'] for row in read(
            base / 'japanese/entries' / f'{bucket}.json')}
        inspected = set()
        if measurement:
            measurement.counters['japanese_buckets'] += 1
        for core_bucket, relative in sorted(core_paths[bucket]):
            if measurement:
                measurement.phase('core_reads')
            payload = read(root / relative, expected=files[relative])
            require(isinstance(payload, list), 'Japanese audit core bucket is not an array')
            if measurement:
                measurement.counters['core_files_read'] += 1
                measurement.phase('core_reconstruction')
            # Reconstruct, compare and release one entry at a time. Timing the
            # whole shard's loop does not require retaining every entry's
            # derived contexts or references until a later comparison pass.
            previous = 0
            for entry in payload:
                eid = entry['id']
                require(type(eid) is int and eid > previous and eid % 1024 == core_bucket
                        and eid not in inspected, 'Japanese audit invalid core entry identity')
                previous = eid
                inspected.add(eid)
                core_entries += 1
                actual, contexts = _contexts(entry)
                expected = _expected_references(actual, contexts, sources, source_index,
                                                source_pos=source_pos, source_english=source_english)
                _authorize_editorial(expected, editorial.get(eid, []), contexts, sources,
                                     source_pos=source_pos)
                pending_editorial.discard(eid)
                observed = {row['key']: row for row in published.get(eid, [])}
                require(set(observed) == set(expected),
                        f'Japanese source coverage missing or extra for entry {eid}')
                for key, reference in expected.items():
                    require(same(observed[key], reference),
                            f'Japanese source text, examples, scope or candidate evidence differs: {eid}/{key}')
                if expected:
                    counts['entry'] += 1
                    counts['definition'] += len(expected)
                    counts['candidate'] += sum(row['status'] == 'candidate' for row in expected.values())
                    counts['supplement'] += sum(row['status'] == 'supplement' for row in expected.values())
                    counts['reviewed'] += sum(row['reviewStatus'] == 'reviewed' for row in expected.values())
                if measurement:
                    core_senses += len(contexts)
                    for context in contexts.values():
                        target_projections += 'hash' in context
                        target_english += 'english' in context
                    context = None
                # Loop variables otherwise retain their last value. Neither
                # diagnostic counting nor comparison keeps an entry context
                # alive while the next entry is reconstructed.
                reference = None
                del actual, contexts, expected, observed
            del payload
        if measurement:
            measurement.phase('core_reconstruction')
        require(set(published) <= inspected, 'Japanese sidecar references an unaudited core entry')
    if measurement:
        measurement.phase('core_reconstruction')
    require(not pending_editorial, 'Japanese editorial registry entry missing from public core')
    require(same(dict(counts), structural_counts), 'Japanese independently computed counts differ')
    if 'entries' in manifest:
        require(type(manifest['entries']) is int and core_entries == manifest['entries'],
                'Japanese audit did not inspect the complete public core')
    if measurement:
        measurement.phase('provenance')
    provenance = []
    for spec in sorted(load_lock()['files'], key=lambda row: row['id']):
        actual = _file_proof(Path(source_dir) / spec['filename'])
        require(same(actual, {'bytes': spec['bytes'], 'sha256': spec['sha256']}),
                'Japanese raw source provenance changed during audit')
        provenance.append({'id': spec['id'], 'version': spec['version'],
                           'filename': spec['filename'], 'url': spec['url'], **actual})
    if measurement:
        measurement.phase('orchestration')
    proof = {
        'files': sorted(verified_files), 'file_count': len(verified_files),
        'bytes': sum(row['bytes'] for row in verified_files.values()),
        'files_sha256': digest(verified_files), 'counts': dict(counts),
        'core_entries_checked': core_entries, 'source_records_checked': len(records),
        'source_records_sha256': records_digest, 'credits_sha256': digest(expected_credits),
        'editorial_registry': editorial_proof, 'raw_source_provenance': provenance,
        'raw_source_provenance_sha256': digest(provenance),
    }
    if measurement:
        measurement.counters.update(
            core_entries=core_entries, core_senses=core_senses,
            source_records=len(records), source_pos_computations=len(source_pos),
            source_english_computations=len(source_english),
            target_projection_computations=target_projections,
            target_english_computations=target_english,
        )
        measurement.finish()
    return proof
