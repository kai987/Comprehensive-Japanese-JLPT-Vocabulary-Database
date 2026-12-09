"""Independent proof for the optional project-authored Japanese learning file.

No production writer, validator, target projection or hash helper is imported.
The committed learning and Japanese editorial registries authorize exact text;
core sense projections, project source hashes and scope are rebuilt here.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / 'scripts/japanese-learning.json'
EDITORIAL = ROOT / 'scripts/japanese-supplements.json'
FILENAME = 'japanese-learning.json'
CAPABILITIES = ('japaneseLearning', 'japaneseLearningEntryCount', 'japaneseLearningNoteCount')
FIELDS = {'id', 'sense', 'definitionKey', 'definitionHash', 'targetHash', 'pairs',
          'explanationZh', 'usageZh', 'collocations', 'distinctionZh',
          'exampleTranslations', 'method', 'reviewStatus', 'contentHash'}
HASH = re.compile(r'[a-f0-9]{64}')
MAX_BYTES = 32 * 1024 * 1024
PROJECT_CREDIT = {
    'id': 'jmdict_ja_supplement', 'name': 'Project-authored Japanese explanations',
    'version': '1', 'url': 'https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database',
    'license': 'CC BY-SA 4.0', 'licenseUrl': 'https://creativecommons.org/licenses/by-sa/4.0/',
    'licenseText': 'Project-authored explanations derived from JMdict sense context are distributed under CC BY-SA 4.0. JMdict is copyright EDRDG; attribution and the share-alike terms apply.',
    'attribution': 'JMdict © EDRDG (https://www.edrdg.org/); Japanese wording authored for this project, with method and human-review status recorded separately.',
    'modifications': 'Original Japanese explanations and examples, not quotations from a Japanese monolingual dictionary. AI-assisted records remain unreviewed until an identified human reviews them.',
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                      allow_nan=False).encode('utf-8')


def digest(value):
    return hashlib.sha256(encode(value)).hexdigest()


def same(left, right):
    return encode(left) == encode(right)


def positive(value):
    return type(value) is int and 0 < value < 2 ** 53


def text(value):
    return isinstance(value, str) and bool(value.strip())


def fingerprint(value):
    return isinstance(value, str) and HASH.fullmatch(value) is not None


def read(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= MAX_BYTES,
            'invalid Japanese learning audit input file: ' + path.name)
    return json.loads(path.read_text(encoding='utf-8'))


def file_proof(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink(), 'invalid Japanese learning audit file: ' + path.name)
    checksum, length = hashlib.sha256(), 0
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            checksum.update(block)
            length += len(block)
    return {'bytes': length, 'sha256': checksum.hexdigest()}


def pairs(value):
    require(isinstance(value, list) and 0 < len(value) <= 1000
            and all(isinstance(row, dict) and set(row) == {'form', 'reading'}
                    and text(row['form']) and text(row['reading']) for row in value),
            'invalid Japanese learning audit pairs')
    rows = [(row['form'], row['reading']) for row in value]
    require(rows == sorted(set(rows)), 'Japanese learning audit pairs must be sorted and unique')
    return set(rows)


def _records(rows):
    require(isinstance(rows, list) and len(rows) <= 10000, 'invalid Japanese learning audit record array')
    previous = (0, 0)
    for row in rows:
        require(isinstance(row, dict) and set(row) == FIELDS, 'invalid Japanese learning audit record fields')
        require(positive(row['id']) and positive(row['sense']) and (row['id'], row['sense']) > previous,
                'invalid, duplicate or unordered Japanese learning audit target')
        previous = (row['id'], row['sense'])
        require(row['definitionKey'] == 'jmdict_ja_supplement:' + str(row['id']) + ':' + str(row['sense'])
                and all(fingerprint(row[key]) for key in ('definitionHash', 'targetHash', 'contentHash')),
                'invalid Japanese learning audit identity or fingerprint')
        require(row['method'] == 'ai_assisted' and row['reviewStatus'] == 'unreviewed',
                'Japanese learning audit cannot confer human approval')
        require(all(text(row[key]) for key in ('explanationZh', 'usageZh', 'distinctionZh')),
                'invalid Japanese learning audit text')
        pairs(row['pairs'])
        for key in ('collocations', 'exampleTranslations'):
            value = row[key]
            require(isinstance(value, list) and len(value) <= 1000 and (key != 'collocations' or bool(value))
                    and all(isinstance(item, dict) and set(item) == {'ja', 'zh'}
                            and text(item['ja']) and text(item['zh']) for item in value),
                    'invalid Japanese learning audit phrases')
        require(row['contentHash'] == digest({key: value for key, value in row.items() if key != 'contentHash'}),
                'Japanese learning audit content fingerprint mismatch')
    return rows


def _target_contexts(entry):
    require(isinstance(entry, dict) and positive(entry.get('id'))
            and {'id', 'forms', 'readings', 'pairs', 'senses'} <= entry.keys()
            <= {'id', 'forms', 'readings', 'pairs', 'senses', 'examples', 'translations', 'notes', 'levels'},
            'invalid Japanese learning audit public core fields')
    require(isinstance(entry['forms'], list) and all(text(value) for value in entry['forms'])
            and isinstance(entry['readings'], list) and bool(entry['readings'])
            and all(text(value) for value in entry['readings']), 'invalid Japanese learning audit forms/readings')
    actual = pairs(entry['pairs'])
    require(all(form in entry['forms'] + entry['readings'] and reading in entry['readings']
                for form, reading in actual), 'Japanese learning audit pair is not an actual core form/reading')
    require(isinstance(entry['senses'], list), 'invalid Japanese learning audit core senses')
    inherited, result, previous = [], {}, 0
    for sense in entry['senses']:
        require(isinstance(sense, dict) and set(sense) == {'id', 'glosses', 'pos', 'restrictions', 'notes'}
                and positive(sense['id']) and sense['id'] > previous,
                'invalid Japanese learning audit core sense identity')
        previous = sense['id']
        require(isinstance(sense['pos'], list) and all(text(tag) for tag in sense['pos'])
                and isinstance(sense['notes'], list) and all(isinstance(note, str) for note in sense['notes']),
                'invalid Japanese learning audit core POS or notes')
        if sense['pos']:
            inherited = sense['pos']
        require(isinstance(sense['restrictions'], list) and all(
            isinstance(item, dict) and set(item) == {'type', 'value'} and item['type'] in {'stagk', 'stagr'}
            and text(item['value']) for item in sense['restrictions']), 'invalid Japanese learning audit restrictions')
        forms = {item['value'] for item in sense['restrictions'] if item['type'] == 'stagk'}
        readings = {item['value'] for item in sense['restrictions'] if item['type'] == 'stagr'}
        allowed = {(form, reading) for form, reading in actual
                   if (not forms or form in forms) and (not readings or reading in readings)}
        require(isinstance(sense['glosses'], list) and all(
            isinstance(gloss, dict) and {'lang', 'text'} <= gloss.keys() <= {'lang', 'text', 'kind'}
            and gloss['lang'] in {'eng', 'jpn', 'zho'} and isinstance(gloss['text'], str)
            and (gloss.get('kind') is None or isinstance(gloss['kind'], str)) for gloss in sense['glosses']),
            'invalid Japanese learning audit core glosses')
        projection = {
            'id': entry['id'], 'forms': entry['forms'], 'readings': entry['readings'],
            'pairs': [{'form': form, 'reading': reading} for form, reading in sorted(actual)],
            'sense': {'id': sense['id'],
                      'glosses': [{'lang': gloss['lang'], 'text': gloss['text'], 'kind': gloss.get('kind')}
                                  for gloss in sense['glosses']],
                      'pos': list(inherited), 'restrictions': sense['restrictions'], 'notes': sense['notes']},
        }
        result[sense['id']] = {'pairs': allowed, 'targetHash': digest(projection)}
    return result


def _editorial(path, needed):
    rows = read(path)
    require(isinstance(rows, list), 'invalid Japanese learning parent editorial registry')
    selected = {}
    for row in rows:
        require(isinstance(row, dict) and positive(row.get('id')) and positive(row.get('sense')),
                'invalid Japanese learning parent editorial identity')
        identity = (row['id'], row['sense'])
        if identity not in needed or 'key' in row:
            continue
        require({'id', 'sense', 'targetHash', 'text'} <= row.keys()
                <= {'id', 'sense', 'targetHash', 'text', 'examples', 'method', 'reviewStatus'}
                and fingerprint(row['targetHash']) and text(row['text'])
                and row.get('method', 'ai_assisted') == 'ai_assisted'
                and row.get('reviewStatus', 'unreviewed') == 'unreviewed',
                'Japanese learning parent editorial must be an unreviewed project supplement')
        examples = row.get('examples', [])
        require(isinstance(examples, list) and all(text(value) for value in examples)
                and identity not in selected, 'invalid or duplicate Japanese learning parent editorial examples')
        selected[identity] = {**row, 'examples': examples, 'method': 'ai_assisted', 'reviewStatus': 'unreviewed'}
    require(needed <= selected.keys(), 'Japanese learning parent editorial authorization is missing')
    return selected


def audit(root, manifest, files, *, registry_path=None, editorial_path=None):
    """Return only the proved new file in files; dependencies never normalize away."""
    root = Path(root)
    version = manifest.get('version')
    require(isinstance(version, str) and re.fullmatch(r'[a-f0-9]{20}', version)
            and root.is_dir() and not root.is_symlink(), 'invalid Japanese learning audit root or version')
    base = root / version
    require(base.is_dir() and not base.is_symlink(), 'invalid Japanese learning audit version directory')
    relative = version + '/' + FILENAME
    registry = Path(registry_path) if registry_path is not None else REGISTRY
    editorial_path = Path(editorial_path) if editorial_path is not None else EDITORIAL
    registry_exists = registry.exists() or registry.is_symlink()
    expected = _records(read(registry)) if registry_exists else []
    registry_proof = file_proof(registry) if registry_exists else None
    present = {name for name in files if name.startswith(version + '/japanese-learning')}
    disk = {path.relative_to(root).as_posix() for path in base.glob('japanese-learning*')}
    declared = any(key in manifest for key in CAPABILITIES)
    if not declared:
        require(not present and not disk, 'undeclared Japanese learning audit files')
        require(not expected or manifest.get('japaneseIndex') != 1,
                'registered Japanese learning records are missing from publication')
        return {'files': [], 'file_count': 0, 'counts': {}, 'registry': registry_proof}
    require(all(key in manifest for key in CAPABILITIES) and type(manifest['japaneseLearning']) is int
            and manifest['japaneseLearning'] == 1 and type(manifest.get('japaneseIndex')) is int
            and manifest['japaneseIndex'] == 1 and type(manifest.get('japaneseBucketCount')) is int
            and manifest['japaneseBucketCount'] == 256, 'invalid Japanese learning audit capability')
    require(present == {relative} and disk == {relative}, 'missing or extra Japanese learning audit files')
    proof = file_proof(root / relative)
    require(same(proof, files[relative]), 'Japanese learning bytes differ from sealed inventory')
    observed = _records(read(root / relative))
    require(same(observed, expected), 'Japanese learning publication differs from the committed registry')
    needed = {row['id'] for row in observed}
    identities = {(row['id'], row['sense']) for row in observed}
    edits = _editorial(editorial_path, identities)
    dependencies = {}

    def checked(relative):
        require(relative in files, 'Japanese learning dependency inventory is missing')
        current = file_proof(root / relative)
        require(same(current, files[relative]), 'Japanese learning dependency differs from sealed inventory')
        dependencies[relative] = current
        return read(root / relative)

    def groups(directory, modulus):
        found = {}
        for bucket in sorted({identity % modulus for identity in needed}):
            rows = checked(version + '/' + directory + '/' + str(bucket) + '.json')
            require(isinstance(rows, list), 'invalid Japanese learning audit dependency array')
            previous = 0
            for row in rows:
                require(isinstance(row, dict) and positive(row.get('id')) and row['id'] > previous
                        and row['id'] % modulus == bucket, 'invalid Japanese learning audit dependency identity')
                previous = row['id']
                if row['id'] in needed:
                    found[row['id']] = row
        require(needed <= found.keys(), 'Japanese learning audit dependency entry is missing')
        return found

    entries = groups('entries', 1024)
    japanese = groups('japanese/entries', 256)
    contexts = {identity: _target_contexts(entry) for identity, entry in entries.items()}
    definitions = {}
    for identity, group in japanese.items():
        require(set(group) == {'id', 'definitions'} and isinstance(group['definitions'], list),
                'invalid Japanese learning audit parent group')
        selected, previous = {}, ''
        for definition in group['definitions']:
            require(isinstance(definition, dict) and text(definition.get('key')) and definition['key'] > previous,
                    'invalid or duplicate Japanese learning audit parent key')
            previous = definition['key']
            selected[definition['key']] = definition
        definitions[identity] = selected
    credits = checked(version + '/japanese/sources.json')
    require(isinstance(credits, list), 'invalid Japanese learning source credits')
    project = [row for row in credits if isinstance(row, dict) and row.get('id') == 'jmdict_ja_supplement']
    require(len(project) == 1 and same(project[0], PROJECT_CREDIT),
            'Japanese learning project attribution or license differs')
    for row in observed:
        target = contexts[row['id']].get(row['sense'])
        edit = edits[row['id'], row['sense']]
        require(target is not None and target['pairs'] and target['targetHash'] == row['targetHash'] == edit['targetHash'],
                'Japanese learning audit target fingerprint changed')
        source = {'source': 'jmdict_ja_supplement', 'sourceEntry': str(row['id']), 'sourceSense': str(row['sense']),
                  'targetHash': edit['targetHash'], 'text': edit['text'], 'examples': edit['examples'],
                  'method': 'ai_assisted'}
        expected_definition = {**source, 'key': row['definitionKey'], 'sourceHash': digest(source),
                               'pairs': [{'form': form, 'reading': reading} for form, reading in sorted(target['pairs'])],
                               'sense': row['sense'], 'status': 'supplement', 'reviewStatus': 'unreviewed'}
        require(row['definitionHash'] == expected_definition['sourceHash']
                and same(definitions[row['id']].get(row['definitionKey']), expected_definition),
                'Japanese learning parent definition differs from its committed editorial authorization')
        require(pairs(row['pairs']) <= target['pairs'], 'Japanese learning audit pairs exceed the permitted parent scope')
        require([example['ja'] for example in row['exampleTranslations']] == edit['examples'],
                'Japanese learning audit examples differ from the complete original sequence')
    counts = {'entry': len(needed), 'note': len(observed),
              'collocation': sum(len(row['collocations']) for row in observed),
              'exampleTranslation': sum(len(row['exampleTranslations']) for row in observed), 'reviewed': 0}
    require(type(manifest['japaneseLearningEntryCount']) is int and type(manifest['japaneseLearningNoteCount']) is int
            and manifest['japaneseLearningEntryCount'] == counts['entry']
            and manifest['japaneseLearningNoteCount'] == counts['note'], 'Japanese learning audit manifest counts differ')
    return {
        'files': [relative], 'file_count': 1, 'bytes': proof['bytes'], 'file_sha256': proof['sha256'],
        'files_sha256': digest({relative: proof}), 'counts': counts,
        'registry': registry_proof, 'parent_editorial_registry': file_proof(editorial_path),
        'dependency_file_count': len(dependencies), 'dependency_files_sha256': digest(dependencies),
        'project_credit_sha256': digest(project[0]),
        'definition_bindings_sha256': digest([{key: row[key] for key in (
            'id', 'sense', 'definitionKey', 'definitionHash', 'targetHash', 'pairs')} for row in observed]),
        'scope': 'Exact project-authored registry text; independent JMdict target and Japanese editorial fingerprints; actual pair restrictions and complete ordered example translations; AI-assisted, human-reviewed count zero.',
    }
