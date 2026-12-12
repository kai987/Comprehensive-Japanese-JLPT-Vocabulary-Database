"""Production export/seal and equivalence proofs for the optional learning file."""
import json
import sqlite3
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from benchmarks import japanese_learning_audit
from scripts import japanese_layer as japanese, japanese_learning as learning, public_catalog as public
from scripts.catalog_local import Catalog
from scripts.chinese_search_validate import verify as verify_chinese_search, FILES as CHINESE_SEARCH_FILES
from tests import test_production_build as production_fixture
from tests import test_japanese_integration as japanese_fixture
from tests.test_japanese_learning import fingerprint, learning_row, reseal, target_hash

comparison = japanese_fixture.comparison


class JapaneseLearningProductionTests(unittest.TestCase):
    def setUp(self):
        self.fixture = production_fixture.ProductionBuildTests(methodName='runTest')
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.legacy, self.legacy_inventory = self.fixture.build(1, 'legacy')
        base = self.fixture.root / 'legacy' / self.legacy['manifest']['version']
        self.entry = json.loads((base / 'entries/1.json').read_text())[0]
        self.edit = {'id': 1, 'sense': 1, 'targetHash': target_hash(self.entry, 1),
                     'text': '合成テストのために書いた日本語の説明。', 'examples': ['語1を使う。'],
                     'method': 'ai_assisted', 'reviewStatus': 'unreviewed'}
        source = {'source': 'jmdict_ja_supplement', 'sourceEntry': '1', 'sourceSense': '1',
                  'targetHash': self.edit['targetHash'], 'text': self.edit['text'],
                  'examples': self.edit['examples'], 'method': 'ai_assisted'}
        definition = {**source, 'key': 'jmdict_ja_supplement:1:1', 'sourceHash': fingerprint(source),
                      'pairs': self.entry['pairs'], 'sense': 1, 'status': 'supplement', 'reviewStatus': 'unreviewed'}
        # A scoped actual-pair subset remains valid; scope is never expanded.
        self.note = learning_row(self.entry, self.edit, definition,
                                 scoped_pairs=[{'form': '語1', 'reading': 'ご1'}])
        self.source_dir = self.fixture.root / 'japanese-sources'
        self.source_dir.mkdir()
        for patcher in (patch('scripts.japanese_sources.load_sources', return_value=japanese_fixture.source_fixture()),
                        patch.object(japanese, 'load_editorial', return_value=[self.edit]),
                        patch.object(learning, 'load', return_value=[self.note])):
            patcher.start()
            self.addCleanup(patcher.stop)

    def build(self, label, **kwargs):
        return self.fixture.build(1, label, japanese_sources=self.source_dir, **kwargs)

    def test_export_keeps_core_and_japanese_v1_bytes_while_sealing_learning(self):
        with patch.object(learning, 'load', return_value=[]):
            old, old_inventory = self.build('ja-only')
        new, inventory = self.build('with-learning')

        # The reverse index intentionally projects Chinese learning explanations.
        # Prove BOTH complete derived indices from their own source rows, then
        # compare every other legacy byte. Do not ignore arbitrary new files.
        def verified_search(label, report, files):
            root = self.fixture.root / label
            version = report['manifest']['version']
            proof = verify_chinese_search(root, report['manifest'], files['files'])
            self.assertEqual(set(proof), {version + '/' + name for name in CHINESE_SEARCH_FILES})
            self.assertEqual(proof, {name: public.hash_file(root / name) for name in proof})
            return {name.removeprefix(version + '/'): value for name, value in proof.items()}

        old_search = verified_search('ja-only', old, old_inventory)
        new_search = verified_search('with-learning', new, inventory)
        self.assertNotEqual(old_search, new_search)

        def without_learning(report, files, search_proof):
            version = report['manifest']['version']
            return {name.removeprefix(version + '/'): proof for name, proof in files['files'].items()
                    if name not in ('manifest.json', version + '/japanese-learning.json')
                    and name.removeprefix(version + '/') not in search_proof
                    and not name.startswith(version + '/learning/')}

        self.assertEqual(without_learning(old, old_inventory, old_search),
                         without_learning(new, inventory, new_search))
        term_path = 'zh-search/terms/' + str(ord(self.note['explanationZh'][0]) % 128) + '.json'
        for label, report, expected in (('ja-only', old, False), ('with-learning', new, True)):
            rows = json.loads((self.fixture.root / label / report['manifest']['version'] /
                               term_path).read_text())
            self.assertEqual(any(text == self.note['explanationZh'] and [1, 1, 3] in postings
                                 for text, postings in rows), expected)
        self.assertNotIn('japaneseLearning', old['manifest'])
        self.assertEqual(new['manifest']['japaneseLearning'], 1)
        self.assertEqual(new['manifest']['japaneseLearningEntryCount'], 1)
        self.assertEqual(new['manifest']['japaneseLearningNoteCount'], 1)
        self.assertEqual(new['manifest']['sources'], old['manifest']['sources'])
        self.assertEqual(new['manifest']['modifications'], old['manifest']['modifications'])
        root = self.fixture.root / 'with-learning'
        path = root / new['manifest']['version'] / learning.FILENAME
        self.assertEqual(json.loads(path.read_text()), [self.note])
        registry = self.fixture.root / 'learning-registry.json'
        editorial = self.fixture.root / 'editorial.json'
        registry.write_text(json.dumps([self.note], ensure_ascii=False))
        editorial.write_text(json.dumps([self.edit], ensure_ascii=False))
        proof = japanese_learning_audit.audit(root, new['manifest'], inventory['files'],
                                            registry_path=registry, editorial_path=editorial)
        self.assertEqual(proof['counts'], {'entry': 1, 'note': 1, 'collocation': 1,
                                          'exampleTranslation': 1, 'reviewed': 0})
        self.assertEqual(proof['files'], [new['manifest']['version'] + '/japanese-learning.json'])

    def test_core_cache_reuses_only_legacy_files_and_regenerates_complete_learning(self):
        cache = self.fixture.root / 'core-cache'
        seed, original = self.build('seed', export_cache=cache)
        warm, observed = self.build('warm', export_cache=cache)
        self.assertFalse(seed['export_cache_reuse'])
        self.assertTrue(warm['export_cache_reuse'])
        self.assertEqual(seed['export_cache_key'], warm['export_cache_key'])
        self.assertEqual(original, observed)
        self.assertFalse(list(cache.rglob('japanese-learning.json')))
        self.assertFalse(list(cache.rglob('zh-search')))
        self.assertIn(warm['manifest']['version'] + '/japanese-learning.json', observed['files'])
        self.assertTrue({warm['manifest']['version'] + '/' + name for name in CHINESE_SEARCH_FILES}
                        <= observed['files'].keys())

    def test_public_inventory_rejects_missing_extra_undeclared_and_symlink_learning(self):
        report, _ = self.build('allowlist')
        root = self.fixture.root / 'allowlist'
        base = root / report['manifest']['version']
        path = base / learning.FILENAME
        raw = path.read_bytes()
        path.unlink()
        with self.assertRaisesRegex(ValueError, 'missing required'):
            public.check(root, self.fixture.producer)
        path.write_bytes(raw)
        extra = base / 'japanese-learning-private.json'
        extra.write_text('[]')
        with self.assertRaisesRegex(ValueError, 'unexpected public file'):
            public.check(root, self.fixture.producer)
        extra.unlink()
        manifest_path = root / 'manifest.json'
        manifest_raw = manifest_path.read_bytes()
        manifest = json.loads(manifest_raw)
        for key in learning.MANIFEST_FIELDS:
            manifest.pop(key)
        manifest.pop('learningIndex')
        manifest.pop('learningCounts')
        manifest_path.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, 'unexpected public file'):
            public.check(root, self.fixture.producer)
        manifest_path.write_bytes(manifest_raw)
        path.unlink()
        path.symlink_to(base / 'entries/1.json')
        with self.assertRaisesRegex(ValueError, 'symlink'):
            public.check(root, self.fixture.producer)

    def test_learning_shards_match_flat_rows_and_reject_moved_or_missing_notes(self):
        report, _ = self.build('shards')
        root = self.fixture.root / 'shards'
        m = report['manifest']
        self.assertEqual(m['learningCounts'][1], [1, 1])
        self.assertEqual(len(m['learningCounts']), 127)
        folder = root / m['version'] / 'learning'
        self.assertEqual(json.loads((folder / '1.json').read_bytes()), [self.note])
        (root / public.INVENTORY).unlink()
        (folder / '0.json').write_text('[]')
        (folder / '1.json').write_text('[]')
        with self.assertRaisesRegex(ValueError, 'learning bucket differs'):
            public.seal(root, self.fixture.producer)
        (folder / '1.json').unlink()
        with self.assertRaisesRegex(ValueError, 'missing required'):
            public.seal(root, self.fixture.producer)
        m['learningCounts'][1] = [True, 1]
        (root / 'manifest.json').write_text(json.dumps(m))
        with self.assertRaisesRegex(ValueError, 'learning bucket counts'):
            public.seal(root, self.fixture.producer)

    def test_reseal_does_not_authorize_changed_learning_target(self):
        report, _ = self.build('reseal')
        root = self.fixture.root / 'reseal'
        path = root / report['manifest']['version'] / learning.FILENAME
        row = dict(self.note, targetHash='0' * 64)
        reseal(row)
        path.write_text(json.dumps([row], ensure_ascii=False))
        (root / public.INVENTORY).unlink()
        with self.assertRaisesRegex(ValueError, 'fingerprint changed'):
            public.seal(root, self.fixture.producer)
        self.assertFalse((root / public.INVENTORY).exists())

    def test_invalid_fixed_registry_fails_without_publishing_partial_output(self):
        bad = reseal(dict(self.note, definitionHash='0' * 64))
        with patch.object(learning, 'load', return_value=[bad]):
            with self.assertRaisesRegex(ValueError, 'fingerprint changed'):
                self.build('failed')
        self.assertFalse((self.fixture.root / 'failed').exists())
        self.assertFalse(list(self.fixture.root.glob('public-*')))
        self.assertFalse(list(self.fixture.root.glob('catalog-build-*')))

    def test_local_catalog_returns_advertised_learning_and_caches_verified_notes(self):
        self.build('local-learning')
        root = self.fixture.root / 'local-learning'
        master = self.fixture.root / 'local-learning-work/master.sqlite'
        priority = self.fixture.root / 'local-learning-priority.sqlite'
        with sqlite3.connect(priority) as db:
            db.executescript('CREATE TABLE metadata(key,value); '
                             'CREATE TABLE level_records(resolved_ent_seq,source,level); '
                             'CREATE TABLE priorities(kind,ent_seq,tier,score,features_json);')
            db.execute('INSERT INTO metadata VALUES(?,?)',
                       ('master_source_sha256', self.legacy['manifest']['snapshot']))
            db.executemany('INSERT INTO level_records VALUES(?,?,?)',
                           [(i, 'fixture', f'N{i}') for i in range(1, 6)])
        legacy = Catalog(master, priority=priority)
        original = legacy.detail(1)
        self.assertNotIn('japaneseLearningNotes', original)
        with patch.object(learning, 'validate_layer', wraps=learning.validate_layer) as validate:
            local = Catalog(master, japanese_catalog=root, priority=priority)
        validate.assert_called_once()
        self.assertEqual(local.manifest()['japaneseLearning'], 1)
        self.assertEqual(local.manifest()['japaneseLearningEntryCount'], 1)
        value = local.detail(1)
        self.assertEqual(value['japaneseStatus'], 'available')
        self.assertEqual(value['japaneseLearningStatus'], 'available')
        self.assertEqual(value['japaneseLearningNotes'], [self.note])
        self.assertEqual({key: content for key, content in value.items() if not key.startswith(('japanese', 'pitchAccent'))}, original)
        self.assertEqual(value.get('pitchAccentStatus'), 'missing')
        self.assertEqual(value.get('pitchAccents'), [])
        study = local.detail(1, study=True)
        keys = ('id', 'forms', 'readings', 'pairs', 'senses', 'japaneseDefinitions', 'japaneseStatus')
        self.assertEqual(study, {key: value[key] for key in keys})
        self.assertIsNone(local.detail(99, study=True))
        newly_in_scope = local.detail(3)
        self.assertEqual(newly_in_scope['levels'], [{'source': 'fixture', 'level': 'N3'}])
        self.assertEqual(newly_in_scope['pitchAccentStatus'], 'missing')
        self.assertEqual(newly_in_scope['pitchAccents'], [])
        self.assertEqual(newly_in_scope['pitchAccentSources'][0]['scope'], ['N1', 'N2', 'N3', 'N4', 'N5'])
        self.assertEqual(Catalog(master, japanese_catalog=root).detail(1)['pitchAccentStatus'], 'out_of_scope')
        value['japaneseLearningNotes'][0]['explanationZh'] = 'Caller mutation must not change the cache'
        read_text = Path.read_text

        def guarded_read(path, *args, **kwargs):
            if path.name == learning.FILENAME:
                raise AssertionError('cached learning file was read again')
            return read_text(path, *args, **kwargs)

        with patch.object(Path, 'read_text', new=guarded_read):
            self.assertEqual(local.detail(1)['japaneseLearningNotes'], [self.note])
            missing = local.detail(2)
        self.assertEqual(missing['japaneseLearningStatus'], 'missing')
        self.assertEqual(missing['japaneseLearningNotes'], [])
        self.assertIsNone(local.detail(99))

    def test_local_catalog_rechecks_learning_binding_after_inventory_validation(self):
        report, inventory = self.build('local-invalid')
        root = self.fixture.root / 'local-invalid'
        master = self.fixture.root / 'local-invalid-work/master.sqlite'
        relative = report['manifest']['version'] + '/' + learning.FILENAME
        row = reseal(dict(self.note, definitionHash='0' * 64))
        (root / relative).write_text(json.dumps([row], ensure_ascii=False))
        inventory['files'][relative] = public.hash_file(root / relative)
        (root / public.INVENTORY).write_text(json.dumps(inventory))
        # Matching raw checksums alone do not validate the fixed parent binding.
        public.check(root, self.fixture.producer)
        with self.assertRaisesRegex(ValueError, 'fingerprint changed'):
            Catalog(master, japanese_catalog=root)


class JapaneseLearningComparisonTests(unittest.TestCase):
    def pair(self):
        old, new = japanese_fixture.JapaneseComparisonGateTests().pair(existing_paging=True)
        relative = 'new/japanese-learning.json'
        new['public_manifest'].update(japaneseLearning=1, japaneseLearningEntryCount=1, japaneseLearningNoteCount=2)
        new['public_files'][relative] = {'bytes': 200, 'sha256': 'f' * 64}
        new['japanese_learning_verification'] = {'files': [relative], 'file_count': 1,
            'files_sha256': fingerprint({relative: new['public_files'][relative]}),
            'counts': {'entry': 1, 'note': 2, 'reviewed': 0}}
        return old, new

    def test_only_proved_learning_file_and_three_fields_are_normalized(self):
        old, new = self.pair()
        original = deepcopy(new)
        left, right, scope = comparison.comparison_pair(old, new)
        self.assertEqual(left, right)
        self.assertEqual(new, original)
        self.assertIn('exact committed text', scope)
        self.assertEqual(right['public_manifest']['browseIndex'], 1)

    def test_unproved_learning_core_changes_and_old_modifications_remain_visible(self):
        for change in ('proof', 'extra', 'core', 'modifications'):
            old, new = self.pair()
            if change == 'proof':
                new.pop('japanese_learning_verification')
            elif change == 'extra':
                new['public_files']['new/japanese-learning-extra.json'] = {'bytes': 1, 'sha256': 'a' * 64}
            elif change == 'core':
                new['public_files']['new/entries/1.json']['sha256'] = 'a' * 64
            else:
                new['public_manifest']['modifications'] = 'Unauthorized rewrite of old attribution'
            with self.subTest(change=change):
                left, right, _ = comparison.comparison_pair(old, new)
                self.assertNotEqual(left, right)

    def test_proof_cannot_strip_another_file_or_stale_inventory_or_claim_human_review(self):
        for change in ('file', 'inventory', 'human', 'count', 'boolean'):
            old, new = self.pair()
            proof = new['japanese_learning_verification']
            if change == 'file':
                proof['files'] = ['new/entries/1.json']
            elif change == 'inventory':
                new['public_files']['new/japanese-learning.json']['sha256'] = 'a' * 64
            elif change == 'human':
                proof['counts']['reviewed'] = 1
            elif change == 'boolean':
                new['public_manifest']['japaneseLearning'] = True
            else:
                new['public_manifest']['japaneseLearningNoteCount'] = 3
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, 'Japanese learning comparison'):
                comparison.comparison_pair(old, new)

    def test_existing_chinese_bytes_cannot_hide_behind_the_learning_extension(self):
        old, new = self.pair()
        new['public_files']['new/chinese-supplements.json']['sha256'] = 'changed'
        with self.assertRaisesRegex(ValueError, 'Chinese public bytes changed'):
            comparison.comparison_pair(old, new)


if __name__ == '__main__':
    unittest.main()
