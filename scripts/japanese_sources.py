"""Pinned Japanese definition sources; offline parsing and explicit downloads.

Public API: load_sources(directory) -> (records, credits).
englishGlosses contains English lemmas; englishDefinitions contains definitions.
Neither is eligible for the Japanese text field. No JMdict sense match is made
here: these records retain the original source's entry and sense identities.
"""

import argparse
import hashlib
import io
import json
import os
import re
import stat
import tarfile
import tempfile
import unicodedata
import urllib.request
import zipfile
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

from lxml import etree as ET


LOCK_PATH = Path(__file__).with_name('japanese-source-lock.json')
SOURCE_IDS = {'wordnet', 'wordnet_english', 'verb_handbook'}
XML_LANG = '{http://www.w3.org/XML/1998/namespace}lang'
POS = {'n': 'n', 'v': 'v', 'a': 'a', 's': 'a', 'r': 'r'}
CHUNK = 1024 * 1024
MAX_HANDBOOK_MEMBER = 4 * CHUNK
MAX_HANDBOOK_TOTAL = 32 * CHUNK


def canonical_hash(record):
    """Hash all source evidence, excluding only the derived sourceHash field."""
    payload = {key: value for key, value in record.items() if key != 'sourceHash'}
    return hashlib.sha256(json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(',', ':')
    ).encode('utf-8')).hexdigest()


def load_lock():
    lock = json.loads(LOCK_PATH.read_text(encoding='utf-8'))
    files = lock.get('files', [])
    if lock.get('schema') != 1 or len(files) != 3:
        raise ValueError('invalid Japanese source lock schema')
    if {row.get('id') for row in files} != SOURCE_IDS:
        raise ValueError('invalid Japanese source lock IDs')
    names = set()
    for row in files:
        name = row.get('filename', '')
        if not name or Path(name).name != name or '\\' in name or name in names:
            raise ValueError('unsafe or duplicate locked filename')
        names.add(name)
        if not isinstance(row.get('bytes'), int) or row['bytes'] <= 0:
            raise ValueError('invalid locked byte length')
        if not re.fullmatch(r'[0-9a-f]{64}', row.get('sha256', '')):
            raise ValueError('invalid locked SHA-256')
        if not row.get('url', '').startswith('https://'):
            raise ValueError('locked source URL must use HTTPS')
    return lock


def _verify_file(path, spec):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'missing or unsafe source file: {path.name}')
    if path.stat().st_size != spec['bytes']:
        raise ValueError(f'source byte length mismatch: {path.name}')
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(CHUNK), b''):
            digest.update(block)
    if digest.hexdigest() != spec['sha256']:
        raise ValueError(f'source SHA-256 mismatch: {path.name}')


def download_sources(directory):
    """Download only missing locked archives, then check exact size and SHA.

    Invalid existing files fail closed. Downloads become visible in the cache
    only after verification; partial files are removed on every failure.
    """
    directory = Path(directory)
    if directory.is_symlink():
        raise ValueError('source cache must not be a symlink')
    directory.mkdir(parents=True, exist_ok=True)
    result = []
    for spec in load_lock()['files']:
        destination = directory / spec['filename']
        if destination.exists() or destination.is_symlink():
            _verify_file(destination, spec)
        else:
            partial = None
            try:
                request = urllib.request.Request(
                    spec['url'], headers={'User-Agent': 'vocab-ja-source-import/1'}
                )
                with urllib.request.urlopen(request, timeout=90) as response:
                    if not response.geturl().startswith('https://'):
                        raise ValueError('source download redirected away from HTTPS')
                    with tempfile.NamedTemporaryFile(
                        dir=directory, prefix='.' + spec['filename'] + '.',
                        suffix='.partial', delete=False
                    ) as output:
                        partial = Path(output.name)
                        size = 0
                        for block in iter(lambda: response.read(CHUNK), b''):
                            size += len(block)
                            if size > spec['bytes']:
                                raise ValueError('download exceeds locked byte length')
                            output.write(block)
                _verify_file(partial, spec)
                os.replace(partial, destination)
            finally:
                if partial is not None:
                    partial.unlink(missing_ok=True)
        result.append({'id': spec['id'], 'file': str(destination),
                       'bytes': spec['bytes'], 'sha256': spec['sha256']})
    return result


def _safe_member_name(name):
    path = PurePosixPath(name)
    if (not name or path.is_absolute() or '\\' in name or ':' in name
            or '..' in path.parts or '.' in name.split('/')):
        raise ValueError(f'unsafe archive member: {name!r}')
    return name


def _read_tar(path, spec):
    """Read two named regular members; never extract paths to the filesystem."""
    wanted = {spec['xmlMember'], spec['licenseMember']}
    found = {}
    with tarfile.open(path, 'r:xz') as archive:
        seen = set()
        for member in archive:
            name = _safe_member_name(member.name)
            if name in seen:
                raise ValueError(f'duplicate archive member: {name}')
            seen.add(name)
            if not (member.isfile() or member.isdir()):
                raise ValueError(f'non-regular archive member: {name}')
            if name not in wanted:
                continue
            limit = spec['xmlBytes'] if name == spec['xmlMember'] else 64 * 1024
            if not member.isfile() or member.size > limit:
                raise ValueError(f'invalid member size or type: {name}')
            if name == spec['xmlMember'] and member.size != spec['xmlBytes']:
                raise ValueError(f'XML byte length mismatch: {name}')
            stream = archive.extractfile(member)
            if stream is None:
                raise ValueError(f'unreadable archive member: {name}')
            with stream:
                data = stream.read(limit + 1)
            if len(data) != member.size:
                raise ValueError(f'truncated archive member: {name}')
            found[name] = data
    if set(found) != wanted:
        raise ValueError('required XML or complete license missing from archive')
    return found[spec['xmlMember']], found[spec['licenseMember']].decode('utf-8')


def _normal_text(value):
    return ' '.join(unicodedata.normalize('NFC', value or '').split())


def _text(element):
    if element is None:
        return ''
    if any(isinstance(node, ET._Entity) for node in element.iter()):
        raise ValueError('XML entities are not permitted in imported source text')
    return _normal_text(''.join(element.itertext()))


def _language(element, inherited):
    return element.get('language', element.get(XML_LANG, inherited)).lower()


def _unique(values):
    return sorted({value for value in values if value})


def _reading(value):
    """Mechanical katakana-to-hiragana normalization, never reading inference."""
    value = unicodedata.normalize('NFKC', value or '').strip()
    if not value or not re.fullmatch(r'[ぁ-ゖァ-ヶーゝゞヽヾ・]+', value):
        return ''
    return ''.join(chr(ord(c) - 0x60) if '\u30a1' <= c <= '\u30f6'
                   or c in 'ヽヾ' else c for c in value)


def _wordnet_pairs(entry):
    lemma = entry.find('Lemma')
    if lemma is None:
        return []
    forms = [lemma] + list(entry.findall('Form'))
    spellings = _unique(_normal_text(form.get('writtenForm', '')) for form in forms)
    readings = []
    for form in forms:
        written = form.get('writtenForm', '')
        if form.get('script') in {'kana', 'hira'} or _reading(written):
            readings.append(_reading(written))
    return [{'form': form, 'reading': reading}
            for form in spellings for reading in _unique(readings)]


def _read_lmf(data, *, language, lexicon_id, version):
    """Read WN-LMF without loading its DTD or resolving external entities."""
    entries, synsets = [], {}
    counts = Counter()
    lexicons = 0
    # The XML parser still reads complete subtrees and rejects malformed input.
    # Only these elements have event handlers; their children remain available
    # until the existing end-event processing and subtree cleanup below.
    context = ET.iterparse(io.BytesIO(data), events=('start', 'end'),
                           tag=('Lexicon', 'LexicalEntry', 'Synset'),
                           load_dtd=False, no_network=True, resolve_entities=False,
                           remove_comments=True)
    for event, element in context:
        if event == 'start':
            if element.tag == 'Lexicon':
                lexicons += 1
                if (element.get('id') != lexicon_id
                        or element.get('version') != version
                        or _language(element, '') != language):
                    raise ValueError('unexpected WordNet lexicon identity or language')
            continue
        if element.tag == 'LexicalEntry':
            lemma = element.find('Lemma')
            if lemma is None or not element.get('id'):
                raise ValueError('WordNet entry is missing its identity or lemma')
            entries.append({
                'id': element.get('id'),
                'lemma': _normal_text(lemma.get('writtenForm', '')),
                'forms': _unique(_normal_text(form.get('writtenForm', ''))
                                 for form in [lemma] + list(element.findall('Form'))),
                'pairs': _wordnet_pairs(element) if language == 'ja' else [],
                'pos': POS.get(lemma.get('partOfSpeech')),
                'senses': [(sense.get('id'), sense.get('synset'))
                           for sense in element.findall('Sense')],
            })
        elif element.tag == 'Synset':
            identity = element.get('id')
            if not identity or identity in synsets:
                raise ValueError('missing or duplicate WordNet synset identity')
            definitions, examples = [], []
            for definition in element.findall('Definition'):
                lang = _language(definition, language)
                counts['definitionsTotal'] += 1
                counts['definitions:' + lang] += 1
                if lang == language:
                    definitions.append(_text(definition))
            for example in element.findall('Example'):
                if _language(example, language) == language:
                    examples.append(_text(example))
            synsets[identity] = {
                'ili': element.get('ili'), 'definitions': _unique(definitions),
                'examples': _unique(examples),
            }
        else:
            continue
        # Release parsed subtrees; the English XML alone is 115 MB.
        element.clear()
        while element.getprevious() is not None:
            del element.getparent()[0]
    if lexicons != 1:
        raise ValueError('expected exactly one WordNet lexicon')
    counts.update({'entries': len(entries), 'synsets': len(synsets),
                   'senses': sum(len(entry['senses']) for entry in entries)})
    return entries, synsets, dict(counts)


def _english_index(entries, synsets):
    lemmas = defaultdict(set)
    for entry in entries:
        for _, synset in entry['senses']:
            if entry['lemma']:
                lemmas[synset].add(entry['lemma'])
    by_ili = defaultdict(list)
    for identity, synset in synsets.items():
        ili = synset['ili']
        if ili and ili != 'in':
            by_ili[ili].append({'englishGlosses': sorted(lemmas[identity]),
                                'englishDefinitions': synset['definitions']})
    # Ambiguous/missing ILI mappings are deliberately not guessed.
    return {ili: rows[0] for ili, rows in by_ili.items() if len(rows) == 1}


def _wordnet_records(entries, synsets, english):
    records = []
    seen = set()
    for entry in entries:
        if entry['pos'] is None:
            continue
        for sense_id, synset_id in entry['senses']:
            if not sense_id or not synset_id:
                raise ValueError('WordNet sense is missing its original identity')
            identity = (entry['id'], sense_id)
            if identity in seen:
                raise ValueError('duplicate WordNet source sense')
            seen.add(identity)
            synset = synsets.get(synset_id)
            if synset is None:
                raise ValueError('WordNet sense references a missing synset')
            if not synset['definitions']:
                continue
            evidence = english.get(synset['ili'], {})
            record = {
                'source': 'wordnet', 'sourceEntry': entry['id'],
                'sourceSense': sense_id,
                'text': '\n'.join(synset['definitions']),
                'examples': synset['examples'], 'pairs': entry['pairs'],
                'pos': [entry['pos']],
                'englishGlosses': evidence.get('englishGlosses', []),
                'englishDefinitions': evidence.get('englishDefinitions', []),
            }
            record['sourceHash'] = canonical_hash(record)
            records.append(record)
    return records


def _handbook_forms(value):
    # Parenthesized alternatives in hyoki are explicit spellings, e.g.
    # 空ける（開ける）. Do not reuse other senses' orthographic variants.
    return _unique(_normal_text(part) for part in re.split(r'[、，,・（）()]', value))


def _handbook_records(path):
    records, counts = [], Counter()
    seen = set()
    total = 0
    with zipfile.ZipFile(path) as archive:
        for member in sorted(archive.infolist(), key=lambda item: item.filename):
            name = _safe_member_name(member.filename)
            if name in seen:
                raise ValueError(f'duplicate archive member: {name}')
            seen.add(name)
            if stat.S_ISLNK(member.external_attr >> 16):
                raise ValueError(f'symlink archive member: {name}')
            if member.is_dir() or not re.fullmatch(r'xml/[^/]+\.headword\.xml', name):
                continue
            total += member.file_size
            if member.file_size > MAX_HANDBOOK_MEMBER or total > MAX_HANDBOOK_TOTAL:
                raise ValueError('handbook XML exceeds uncompressed size limit')
            data = archive.read(member)
            parser = ET.XMLParser(load_dtd=False, no_network=True,
                                  resolve_entities=False, remove_comments=True)
            root = ET.fromstring(data, parser=parser)
            if root.tag != 'headword' or _language(root, '') != 'ja':
                raise ValueError('unexpected handbook document identity or language')
            reading = _reading(_text(root.find('verb_kana')))
            fallback_forms = _handbook_forms(_text(root.find('verb')))
            if not reading or not fallback_forms:
                raise ValueError('handbook entry is missing an explicit form or reading')
            source_entry = PurePosixPath(name).name.removesuffix('.headword.xml')
            counts['entries'] += 1
            sense_ids = set()
            for definition in root.findall('./definitions/definition'):
                sense_id = definition.get('no', '')
                if not sense_id or sense_id in sense_ids:
                    raise ValueError('missing or duplicate handbook sense identity')
                sense_ids.add(sense_id)
                counts['definitionsTotal'] += 1
                gloss = definition.find('gosyaku')
                if gloss is None or _language(gloss, _language(definition, 'ja')) != 'ja':
                    counts['definitionsExcludedLanguage'] += 1
                    continue
                text = _text(gloss)
                if not text:
                    counts['definitionsEmpty'] += 1
                    continue
                forms = _handbook_forms(_text(definition.find('hyoki'))) or fallback_forms
                examples = []
                # Deliberately ignore collocation/corpus_examples, explanations,
                # quotations and every other descendant example collection.
                for example in definition.findall('./examples/example'):
                    if _language(example, _language(definition, 'ja')) == 'ja':
                        sentence = _text(example).replace('｛', '').replace('｝', '')
                        if sentence:
                            examples.append(sentence)
                counts['directExamples'] += len(examples)
                record = {
                    'source': 'verb_handbook', 'sourceEntry': source_entry,
                    'sourceSense': sense_id, 'text': text,
                    'examples': _unique(examples),
                    'pairs': [{'form': form, 'reading': reading} for form in forms],
                    'pos': ['v'], 'englishGlosses': [], 'englishDefinitions': [],
                }
                record['sourceHash'] = canonical_hash(record)
                records.append(record)
    if not counts['entries']:
        raise ValueError('handbook archive has no recognized XML entries')
    return records, dict(counts)


def _credits(wordnet_license, english_license):
    return [
        {
            'id': 'wordnet', 'name': 'Japanese WordNet', 'version': '2.1',
            'url': 'https://bond-lab.github.io/wnja/jpn/downloads.html',
            'license': 'Japanese WordNet License',
            'licenseUrl': 'https://bond-lab.github.io/wnja/license.txt',
            'licenseText': wordnet_license,
            'attribution': ('Japanese WordNet 2.1 © 2009–2011 NICT; '
                            '© 2012–2015, 2018–2020 Francis Bond; '
                            '© 2016–2017, 2021–2026 Francis Bond and '
                            'Takayuki Kuribayashi. '
                            'https://bond-lab.github.io/wnja/'),
            'modifications': ('Extracted Japanese definitions and examples; explicit '
                              'forms/readings normalized; English-language '
                              'definitions excluded; aligned English evidence by '
                              'unique ILI; source identities retained.'),
        },
        {
            'id': 'wordnet_english',
            'name': 'OMW English Wordnet based on WordNet 3.0', 'version': '2.0',
            'url': 'https://github.com/omwn/omw-data/releases/tag/v2.0',
            'license': 'Princeton WordNet 3.0 License',
            'licenseUrl': 'https://wordnet.princeton.edu/license-and-commercial-use',
            'licenseText': english_license,
            'attribution': ('WordNet 3.0 Copyright 2006 by Princeton University. '
                            'Christiane Fellbaum (ed.), WordNet: An Electronic '
                            'Lexical Database, MIT Press, 1998. OMW export 2.0.'),
            'modifications': ('English lemmas and definitions used only as separate '
                              'matching evidence for uniquely aligned ILI concepts.'),
        },
        {
            'id': 'verb_handbook', 'name': '基本動詞ハンドブック',
            'version': '2023-12-04',
            'url': 'https://doi.org/10.15084/0002000145',
            'license': 'CC-BY-SA-4.0',
            'licenseUrl': 'https://creativecommons.org/licenses/by-sa/4.0/',
            'licenseText': ('Creative Commons Attribution-ShareAlike 4.0 '
                            'International (CC BY-SA 4.0). The NINJAL repository '
                            'licenses the XML dataset under this license. Its '
                            'readme explicitly applies the same license to audio '
                            'and video. Legal code: '
                            'https://creativecommons.org/licenses/by-sa/4.0/legalcode. '
                            'License evidence: https://repository.ninjal.ac.jp/'
                            'record/2000145/files/readme_ja.txt'),
            'attribution': ('パルデシ, プラシャント (Pardeshi, Prashant) 編, '
                            '『基本動詞ハンドブック』, 東京: 国立国語研究所 研究系, '
                            '2023, version 2023-12-04. '
                            'https://doi.org/10.15084/0002000145'),
            'modifications': ('Extracted Japanese gosyaku definitions, sense-specific '
                              'orthography and direct teaching examples; whitespace '
                              'normalized and teaching-example target braces removed. '
                              'Excluded corpus quotations, media and other sections. '
                              'Adapted data remains CC BY-SA 4.0.'),
        },
    ]


def _load(directory, *, include_forms=False):
    directory = Path(directory)
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError('missing or unsafe Japanese source cache')
    specs = {row['id']: row for row in load_lock()['files']}
    for spec in specs.values():
        _verify_file(directory / spec['filename'], spec)
    english_xml, english_license = _read_tar(
        directory / specs['wordnet_english']['filename'], specs['wordnet_english'])
    en_entries, en_synsets, en_stats = _read_lmf(
        english_xml, language='en', lexicon_id='omw-en', version='2.0')
    del english_xml
    english = _english_index(en_entries, en_synsets)
    del en_entries, en_synsets
    japanese_xml, japanese_license = _read_tar(
        directory / specs['wordnet']['filename'], specs['wordnet'])
    entries, synsets, wn_stats = _read_lmf(
        japanese_xml, language='ja', lexicon_id='wnja', version='2.1')
    del japanese_xml
    records = _wordnet_records(entries, synsets, english)
    used = {synset for entry in entries for _, synset in entry['senses']}
    wn_stats['referencedSynsets'] = len(used)
    wn_stats['referencedSynsetsWithUniqueEnglishILI'] = sum(
        synsets[key]['ili'] in english for key in used if key in synsets)
    handbook, hb_stats = _handbook_records(directory / specs['verb_handbook']['filename'])
    if hb_stats['entries'] != specs['verb_handbook']['xmlMembers']:
        raise ValueError('handbook entry count does not match source lock')
    records.extend(handbook)
    records.sort(key=lambda row: (row['source'], row['sourceEntry'], row['sourceSense']))
    for source, stats in [('wordnet', wn_stats), ('verb_handbook', hb_stats)]:
        rows = [row for row in records if row['source'] == source]
        stats['records'] = len(rows)
        stats['recordsWithoutExplicitReading'] = sum(not row['pairs'] for row in rows)
        stats['recordsWithEnglishEvidence'] = sum(bool(row['englishGlosses'] or
                                                      row['englishDefinitions']) for row in rows)
    result = (records, _credits(japanese_license, english_license), {
        'wordnet': wn_stats, 'wordnet_english': en_stats, 'verb_handbook': hb_stats}
    )
    if include_forms:
        entry_forms = {entry['id']: entry['forms'] for entry in entries}
        forms_by_key = {
            f'{row["source"]}:{row["sourceEntry"]}:{row["sourceSense"]}': (
                entry_forms[row['sourceEntry']] if row['source'] == 'wordnet'
                else _unique(pair['form'] for pair in row['pairs']))
            for row in records
        }
        return (*result, forms_by_key)
    return result


def load_sources(directory):
    """Load verified local archives; return source records and complete credits.

    This function never downloads. Records without an explicitly supplied
    reading retain pairs=[] and must not be assigned a guessed JMdict reading.
    """
    records, credits, _ = _load(directory)
    return records, credits


def load_coverage_sources(directory):
    """Add explicit original forms for coverage-only lexical upper bounds.

    Forms without readings are not usable as exact-pair matching evidence.
    This auxiliary mapping deliberately does not change source record hashes.
    """
    records, credits, _, forms_by_key = _load(directory, include_forms=True)
    return records, credits, forms_by_key


def inspect_sources(directory):
    """Return actual counts after the same integrity and parsing checks."""
    _, _, statistics = _load(directory)
    return statistics


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('download', 'inspect'))
    parser.add_argument('--directory', required=True, type=Path,
                        help='local cache directory for the three pinned archives')
    args = parser.parse_args(argv)
    try:
        result = (download_sources if args.command == 'download' else inspect_sources)(args.directory)
    except (OSError, ValueError, KeyError, TypeError, EOFError, ET.XMLSyntaxError,
            tarfile.TarError, zipfile.BadZipFile) as error:
        parser.exit(1, f'Japanese sources rejected: {error}\n')
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))


if __name__ == '__main__':
    main()
