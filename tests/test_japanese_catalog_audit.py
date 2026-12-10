"""Resealed tampering must fail the independent Japanese source proof."""

import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from benchmarks import japanese_catalog_audit as ja


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode()).hexdigest()


class JapaneseCatalogAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.root = self.work / 'public'
        self.version = 'a' * 20
        self.base = self.root / self.version
        self.source_dir = self.work / 'raw'
        self.source_dir.mkdir()
        self.registry = self.work / 'editorial.json'
        self.registry.write_text('[]')
        self.entry = {
            'id': 1, 'forms': ['開ける', '空ける'], 'readings': ['あける'],
            'pairs': [{'form': '空ける', 'reading': 'あける'},
                      {'form': '開ける', 'reading': 'あける'}],
            'senses': [
                {'id': 1, 'glosses': [{'lang': 'eng', 'text': 'open'}], 'pos': ['v1'],
                 'restrictions': [{'type': 'stagk', 'value': '開ける'}], 'notes': []},
                {'id': 2, 'glosses': [{'lang': 'eng', 'text': 'empty'}], 'pos': [],
                 'restrictions': [{'type': 'stagk', 'value': '空ける'}], 'notes': []},
            ],
        }
        self.other = {'id': 2, 'forms': ['木'], 'readings': ['き'],
                      'pairs': [{'form': '木', 'reading': 'き'}],
                      'senses': [{'id': 1, 'glosses': [{'lang': 'eng', 'text': 'tree'}],
                                  'pos': ['n'], 'restrictions': [], 'notes': []}]}
        self.sources = [self.source('wordnet', 'w1', '1', '開ける', ['v'], ['open']),
                        self.source('verb_handbook', 'h1', '1', '空ける', ['v'], []),
                        self.source('wordnet', 'wrong-pos', '1', '開ける', ['n'], ['open'])]
        self.credits = [{
            'id': identity, 'name': identity, 'version': '1',
            'url': 'https://example.org/source', 'license': 'original license',
            'licenseUrl': 'https://example.org/license',
            'licenseText': identity + ' COMPLETE ORIGINAL LICENSE',
            'attribution': identity + ' ORIGINAL ATTRIBUTION',
            'modifications': 'explicitly recorded extraction',
        } for identity in ('wordnet', 'wordnet_english', 'verb_handbook')]
        self.lock = {'files': []}
        for identity in ('wordnet', 'wordnet_english', 'verb_handbook'):
            path = self.source_dir / (identity + '.bin')
            path.write_bytes((identity + ' pinned original input').encode())
            self.lock['files'].append({'id': identity, 'version': '1', 'filename': path.name,
                                       'url': 'https://example.org/' + path.name,
                                       'bytes': path.stat().st_size,
                                       'sha256': hashlib.sha256(path.read_bytes()).hexdigest()})
        for target, value in [('EDITORIAL', self.registry),
                              ('load_sources', lambda directory: (copy.deepcopy(self.sources),
                                                                 copy.deepcopy(self.credits))),
                              ('load_lock', lambda: copy.deepcopy(self.lock))]:
            patcher = patch.object(ja, target, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.manifest = {
            'version': self.version, 'entries': 2, 'japaneseIndex': 1,
            'japaneseBucketCount': 256,
        }
        self.write('entries/1.json', [self.entry])
        self.write('entries/2.json', [self.other])
        self.definitions = [self.reference(self.sources[0]), self.reference(self.sources[1])]
        self.publish(self.definitions)

    def source(self, source, entry, sense, form, pos, english):
        row = {'source': source, 'sourceEntry': entry, 'sourceSense': sense,
               'text': '元の日本語定義。', 'examples': ['元の教学例文。'],
               'pairs': [{'form': form, 'reading': 'あける'}], 'pos': pos,
               'englishGlosses': english, 'englishDefinitions': []}
        row['sourceHash'] = fingerprint(row)
        return row

    def target_hash(self, number):
        sense = copy.deepcopy(self.entry['senses'][number - 1])
        sense['pos'] = ['v1']  # The second sense inherits the first sense's POS.
        sense['glosses'] = [{'lang': gloss['lang'], 'text': gloss['text'], 'kind': None}
                            for gloss in sense['glosses']]
        return fingerprint({'id': self.entry['id'], 'forms': self.entry['forms'],
                            'readings': self.entry['readings'], 'pairs': self.entry['pairs'],
                            'sense': sense})

    def reference(self, source):
        row = {key: copy.deepcopy(source[key]) for key in (
            'source', 'sourceEntry', 'sourceSense', 'sourceHash', 'text', 'examples', 'pairs')}
        row.update(key=f'{source["source"]}:{source["sourceEntry"]}:{source["sourceSense"]}',
                   status='reference', method='exact_pair_pos', reviewStatus='unreviewed')
        if source['sourceEntry'] == 'w1':
            row.update(status='candidate', method='english_gloss_overlap',
                       candidates=[{'sense': 1, 'sharedGlosses': ['open'],
                                    'targetHash': self.target_hash(1)}])
        return row

    def write(self, name, value):
        path = self.base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')

    def publish(self, definitions):
        definitions = sorted(copy.deepcopy(definitions), key=lambda row: row['key'])
        index = []
        for bucket in range(256):
            rows = [{'id': 1, 'definitions': definitions}] if bucket == 1 and definitions else []
            self.write(f'japanese/entries/{bucket}.json', rows)
            index.append([bucket, len(rows), len(definitions) if rows else 0])
        self.write('japanese/index.json', index)
        self.write('japanese/sources.json', sorted(
            [*self.credits, dict(ja.PROJECT_CREDIT)], key=lambda row: row['id']))
        self.manifest.update(japaneseEntryCount=int(bool(definitions)),
                             japaneseDefinitionCount=len(definitions),
                             japaneseCandidateCount=sum(row['status'] == 'candidate' for row in definitions),
                             japaneseSupplementCount=sum(row['status'] == 'supplement' for row in definitions),
                             japaneseReviewedCount=sum(row['reviewStatus'] == 'reviewed' for row in definitions))

    def inventory(self):
        return {path.relative_to(self.root).as_posix(): {
            'bytes': path.stat().st_size, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
            for path in self.base.rglob('*.json')}

    def audit(self):
        return ja.audit(self.root, self.manifest, self.inventory(), self.source_dir)

    def test_complete_source_and_core_proof_has_version_prefixed_files(self):
        proof = self.audit()
        self.assertEqual(proof['file_count'], 258)
        self.assertEqual(proof['core_entries_checked'], 2)
        self.assertEqual(proof['source_records_checked'], 3)
        self.assertEqual(proof['counts'], {'entry': 1, 'definition': 2, 'candidate': 1,
                                          'supplement': 0, 'reviewed': 0})
        self.assertTrue(all(path.startswith(self.version + '/japanese/') for path in proof['files']))
        self.assertEqual(len(proof['raw_source_provenance_sha256']), 64)

    def test_target_hash_is_computed_once_only_for_used_senses(self):
        extra = self.source('wordnet', 'w2', '1', '開ける', ['v'], ['open'])
        self.sources.append(extra)
        reference = self.reference(extra)
        reference.update(status='candidate', method='english_gloss_overlap',
                         candidates=copy.deepcopy(self.definitions[0]['candidates']))
        self.publish([*self.definitions, reference])
        original = ja.digest
        observed = []

        def record(value):
            if isinstance(value, dict) and set(value) == {'id', 'forms', 'readings', 'pairs', 'sense'}:
                observed.append((value['id'], value['sense']['id']))
            return original(value)

        with patch.object(ja, 'digest', record):
            proof = self.audit()
        self.assertEqual(proof['core_entries_checked'], 2)
        self.assertEqual(proof['counts']['candidate'], 2)
        self.assertEqual(observed, [(1, 1)])

    def test_deferred_hash_retains_each_senses_pos_and_pair_restrictions(self):
        entry = copy.deepcopy(self.entry)
        entry['senses'].append({'id': 3, 'glosses': [{'lang': 'eng', 'text': 'opening'}],
                                'pos': ['n'], 'restrictions': [], 'notes': []})
        actual, contexts = ja._contexts(entry)
        self.assertEqual(contexts[1]['pos'], {'v'})
        self.assertEqual(contexts[2]['pos'], {'v'})
        self.assertEqual(contexts[3]['pos'], {'n'})
        self.assertEqual(contexts[1]['pairs'], {('開ける', 'あける')})
        self.assertEqual(contexts[2]['pairs'], {('空ける', 'あける')})
        self.assertEqual(contexts[3]['pairs'], actual)
        self.assertEqual(ja._target_hash(contexts[1]), self.target_hash(1))
        self.assertEqual(ja._target_hash(contexts[2]), self.target_hash(2))
        sense = {**entry['senses'][2], 'glosses': [{'lang': 'eng', 'text': 'opening', 'kind': None}]}
        self.assertEqual(ja._target_hash(contexts[3]), fingerprint({
            'id': entry['id'], 'forms': entry['forms'], 'readings': entry['readings'],
            'pairs': entry['pairs'], 'sense': sense}))

    def test_nonfinite_json_in_an_unused_core_sense_is_rejected(self):
        other = copy.deepcopy(self.other)
        other['senses'][0]['notes'] = ['NUMBER_PLACEHOLDER']
        raw = json.dumps([other], ensure_ascii=False)
        for token in ('NaN', 'Infinity', '-Infinity', '1e999', '-1e999'):
            with self.subTest(token=token):
                (self.base / 'entries/2.json').write_text(
                    raw.replace('"NUMBER_PLACEHOLDER"', token), encoding='utf-8')
                with self.assertRaisesRegex(ValueError, 'non-finite JSON number'):
                    self.audit()

    def test_lone_surrogate_in_unused_core_keys_and_values_is_rejected(self):
        for notes in (['\ud800'], ['\udfff'], [{'\ud800': 'value'}], [{'\udfff': 'value'}]):
            with self.subTest(notes=repr(notes)):
                other = copy.deepcopy(self.other)
                other['senses'][0]['notes'] = notes
                (self.base / 'entries/2.json').write_text(
                    json.dumps([other], ensure_ascii=True), encoding='utf-8')
                with self.assertRaises(UnicodeEncodeError):
                    self.audit()

    def test_valid_surrogate_pairs_and_literal_backslash_u_remain_valid(self):
        other = copy.deepcopy(self.other)
        other['senses'][0]['notes'] = ['\U0001f600', r'\ud800', {'\U0001f600': r'\udfff'}]
        path = self.base / 'entries/2.json'
        path.write_text(json.dumps([other], ensure_ascii=True), encoding='utf-8')
        self.assertEqual(ja.read(path), [other])
        self.assertEqual(self.audit()['core_entries_checked'], 2)

    def test_verified_read_preserves_strict_json_and_unicode_behavior(self):
        path = self.work / 'reader.json'
        valid = [b'[\r\n1,\rtrue,\n1.0]',
                 '["木", "😀", "\\\\ud800"]'.encode('utf-8'),
                 b'["\\ud83d\\ude00", {"\\ud83d\\ude00":"\\\\udfff"}]']
        invalid = [b'\xef\xbb\xbf[]', b'["\xff"]', b'[\r\n1,\r]',
                   b'[NaN]', b'[Infinity]', b'[-Infinity]', b'[1e999]', b'[-1e999]',
                   b'["\\ud800"]', b'[{"\\udfff":"value"}]']
        for raw in valid + invalid:
            with self.subTest(raw=raw):
                path.write_bytes(raw)
                proof = {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
                if raw in valid:
                    self.assertEqual(ja.read(path, expected=proof), ja.read(path))
                else:
                    try:
                        ja.read(path)
                    except (ValueError, UnicodeError) as original:
                        with self.assertRaises(type(original)) as observed:
                            ja.read(path, expected=proof)
                        self.assertEqual(observed.exception.args, original.args)
                    else:
                        self.fail('malformed input unexpectedly passed the strict reader')

    def test_verified_read_rechecks_changed_bytes_types_and_symlinks(self):
        path = self.work / 'reader.json'
        raw = b'[1]'
        path.write_bytes(raw)
        proof = {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
        self.assertEqual(ja.read(path, expected=proof), [1])
        path.write_bytes(b'[2]')
        with self.assertRaisesRegex(ValueError, 'sealed inventory'):
            ja.read(path, expected=proof)
        path.write_bytes(raw)
        with self.assertRaisesRegex(ValueError, 'sealed inventory'):
            ja.read(path, expected={**proof, 'bytes': float(len(raw))})
        target = self.work / 'same-bytes.json'
        target.write_bytes(raw)
        path.unlink()
        path.symlink_to(target)
        with self.assertRaisesRegex(ValueError, 'invalid audit input file'):
            ja.read(path, expected=proof)

    def test_null_core_inventory_proof_cannot_bypass_reverification(self):
        self.assertEqual(self.audit()['core_entries_checked'], 2)
        inventory = self.inventory()
        inventory[self.version + '/entries/2.json'] = None
        with self.assertRaisesRegex(ValueError, 'core bytes differ from sealed inventory'):
            ja.audit(self.root, self.manifest, inventory, self.source_dir)

    def test_canonical_comparison_preserves_json_types_and_rejects_nonfinite_values(self):
        self.assertFalse(ja.same({'value': True}, {'value': 1}))
        self.assertFalse(ja.same({'value': 1}, {'value': 1.0}))
        self.assertTrue(ja.same({'値': '木', 'number': -0.0}, {'number': -0.0, '値': '木'}))
        for value in (float('nan'), float('inf'), -float('inf')):
            with self.subTest(value=value), self.assertRaises(ValueError):
                ja.encode({'value': value})

    def test_resealed_source_text_examples_and_hash_changes_are_rejected(self):
        for field, value in [('text', '伪造的定义。'), ('examples', ['伪造的例句。']),
                             ('sourceHash', 'f' * 64)]:
            with self.subTest(field=field):
                rows = copy.deepcopy(self.definitions)
                rows[0][field] = value
                self.publish(rows)
                with self.assertRaisesRegex(ValueError, 'source text, examples, scope or candidate'):
                    self.audit()

    def test_resealed_omitted_source_or_entire_entry_cannot_pass_counts(self):
        for rows in ([self.definitions[0]], []):
            with self.subTest(definitions=len(rows)):
                self.publish(rows)
                with self.assertRaisesRegex(ValueError, 'coverage missing or extra'):
                    self.audit()

    def test_reference_scope_cannot_move_to_another_actual_target_pair(self):
        rows = copy.deepcopy(self.definitions)
        rows[1]['pairs'] = [{'form': '開ける', 'reading': 'あける'}]
        self.publish(rows)
        # The forged pair is a real core pair allowed by a different sense;
        # generic structural validation cannot prove the original source scope.
        with self.assertRaisesRegex(ValueError, 'source text, examples, scope or candidate'):
            self.audit()

    def test_extra_source_with_incompatible_pos_is_rejected(self):
        extra = self.reference(self.sources[2])
        self.publish([*self.definitions, extra])
        with self.assertRaisesRegex(ValueError, 'coverage missing or extra'):
            self.audit()

    def test_english_definition_does_not_authorize_whole_lemma_candidate(self):
        self.sources[0]['englishGlosses'] = ['unfasten']
        self.sources[0]['englishDefinitions'] = ['open']
        self.sources[0]['sourceHash'] = fingerprint({key: value for key, value in self.sources[0].items()
                                                   if key != 'sourceHash'})
        rows = copy.deepcopy(self.definitions)
        rows[0]['sourceHash'] = self.sources[0]['sourceHash']
        self.publish(rows)
        with self.assertRaisesRegex(ValueError, 'source text, examples, scope or candidate'):
            self.audit()

    def test_resealed_complete_license_or_attribution_change_is_rejected(self):
        for field in ('licenseText', 'attribution'):
            self.publish(self.definitions)
            credits = json.loads((self.base / 'japanese/sources.json').read_text())
            credits[0][field] = 'Different but structurally valid content'
            self.write('japanese/sources.json', credits)
            with self.assertRaisesRegex(ValueError, 'credits or complete license'):
                self.audit()

    def test_reviewed_source_requires_the_repository_editorial_record(self):
        rows = copy.deepcopy(self.definitions)
        rows[0].pop('candidates')
        rows[0].update(status='reviewed', method='human', reviewStatus='reviewed',
                       reviewer='Reviewer', reviewDate='2026-12-09', sense=1,
                       targetHash=self.target_hash(1))
        self.publish(rows)
        with self.assertRaisesRegex(ValueError, 'source text, examples, scope or candidate'):
            self.audit()
        editorial = {'id': 1, 'key': rows[0]['key'], 'sourceHash': rows[0]['sourceHash'],
                     'sense': 1, 'targetHash': self.target_hash(1), 'method': 'human',
                     'reviewStatus': 'reviewed', 'reviewer': 'Reviewer', 'reviewDate': '2026-12-09'}
        self.registry.write_text(json.dumps([editorial]))
        self.assertEqual(self.audit()['counts']['reviewed'], 1)
        editorial['sourceHash'] = 'c' * 64
        self.registry.write_text(json.dumps([editorial]))
        with self.assertRaisesRegex(ValueError, 'fingerprint changed'):
            self.audit()

    def test_supplement_requires_exact_committed_text_and_target_fingerprint(self):
        edit = {'id': 1, 'sense': 2, 'targetHash': self.target_hash(2),
                'text': '独自に書いた説明。', 'examples': [],
                'method': 'ai_assisted', 'reviewStatus': 'unreviewed'}
        source = {'source': 'jmdict_ja_supplement', 'sourceEntry': '1', 'sourceSense': '2',
                  'targetHash': edit['targetHash'], 'text': edit['text'],
                  'examples': [], 'method': edit['method']}
        row = {**source, 'key': 'jmdict_ja_supplement:1:2', 'sourceHash': fingerprint(source),
               'pairs': [{'form': '空ける', 'reading': 'あける'}], 'status': 'supplement',
               'sense': 2, 'reviewStatus': 'unreviewed'}
        self.publish([*self.definitions, row])
        with self.assertRaisesRegex(ValueError, 'coverage missing or extra'):
            self.audit()
        self.registry.write_text(json.dumps([edit]))
        self.assertEqual(self.audit()['counts']['supplement'], 1)
        edit['text'] = '登録内容を変えた。'
        self.registry.write_text(json.dumps([edit]))
        with self.assertRaisesRegex(ValueError, 'source text, examples, scope or candidate'):
            self.audit()
        edit['targetHash'] = 'e' * 64
        self.registry.write_text(json.dumps([edit]))
        with self.assertRaisesRegex(ValueError, 'target fingerprint changed'):
            self.audit()

    def test_missing_and_extra_files_and_unregistered_extension_are_rejected(self):
        inventory = self.inventory()
        inventory.pop(self.version + '/japanese/entries/255.json')
        with self.assertRaisesRegex(ValueError, 'missing or extra Japanese files'):
            ja.audit(self.root, self.manifest, inventory, self.source_dir)
        self.write('japanese/unknown.json', [])
        with self.assertRaisesRegex(ValueError, 'missing or extra Japanese files'):
            self.audit()
        legacy = {'version': self.version, 'entries': 2}
        with self.assertRaisesRegex(ValueError, 'unregistered'):
            ja.audit(self.root, legacy, self.inventory(), self.source_dir)

    def test_raw_provenance_and_inventory_json_types_cannot_be_substituted(self):
        path = self.source_dir / self.lock['files'][0]['filename']
        path.write_bytes(b'x' * path.stat().st_size)
        with self.assertRaisesRegex(ValueError, 'raw source provenance changed'):
            self.audit()
        inventory = self.inventory()
        name = self.version + '/japanese/index.json'
        inventory[name]['bytes'] = float(inventory[name]['bytes'])
        with self.assertRaisesRegex(ValueError, 'sealed inventory'):
            ja.audit(self.root, self.manifest, inventory, self.source_dir)

    def test_core_target_hash_and_complete_core_coverage_are_checked(self):
        rows = copy.deepcopy(self.definitions)
        rows[0]['candidates'][0]['targetHash'] = 'd' * 64
        self.publish(rows)
        with self.assertRaisesRegex(ValueError, 'target fingerprint'):
            self.audit()
        self.publish(self.definitions)
        self.manifest['entries'] = 3
        with self.assertRaisesRegex(ValueError, 'complete public core'):
            self.audit()


if __name__ == '__main__':
    unittest.main()
