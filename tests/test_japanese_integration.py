"""Optional Japanese sidecars must not alter legacy data or weaken proof gates."""
import copy
import importlib.util
import json
import shutil
import sqlite3
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import japanese_layer as ja, public_catalog as pc, production_build as pb
from scripts import japanese_learning as learning
from scripts.catalog_local import Catalog
from tests import test_production_build as production_fixture


BENCHMARKS = Path(__file__).resolve().parents[1] / 'benchmarks'
sys.path.insert(0, str(BENCHMARKS))
SPEC = importlib.util.spec_from_file_location('japanese_integration_comparison', BENCHMARKS / 'data-build-performance.py')
comparison = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(comparison)


def source_fixture():
    record = {'source': 'wordnet', 'sourceEntry': 'fixture-entry', 'sourceSense': 'fixture-sense',
              'text': '一番目の語を説明する文。', 'examples': ['語1を説明する。'],
              'pairs': [{'form': '語1', 'reading': 'ご1'}], 'pos': ['n'],
              'englishGlosses': ['word 1'], 'englishDefinitions': []}
    record['sourceHash'] = ja.digest(record)
    credits = [dict(ja.SUPPLEMENT_CREDIT, id=source, name=source)
               for source in ('wordnet', 'wordnet_english', 'verb_handbook')]
    return [record], credits


class JapaneseProductionIntegrationTests(unittest.TestCase):
    def setUp(self):
        # Reuse the small public, licensed source fixture, not a frozen private
        # exam list or a preassembled export. The production path is exercised.
        self.fixture = production_fixture.ProductionBuildTests(methodName='runTest')
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.source_dir = self.fixture.root / 'japanese-source-fixture'
        self.source_dir.mkdir()
        sources = patch('scripts.japanese_sources.load_sources', return_value=source_fixture())
        editorial = patch.object(ja, 'load_editorial', return_value=[])
        learning_registry = patch.object(learning, 'load', return_value=[])
        sources.start()
        editorial.start()
        learning_registry.start()
        self.addCleanup(sources.stop)
        self.addCleanup(editorial.stop)
        self.addCleanup(learning_registry.stop)

    def test_optional_layer_keeps_every_legacy_public_file_byte(self):
        old, old_inventory = self.fixture.build(1, 'legacy')
        new, new_inventory = self.fixture.build(1, 'japanese', japanese_sources=self.source_dir)
        self.assertNotEqual(old['manifest']['version'], new['manifest']['version'])
        self.assertNotIn('japaneseIndex', old['manifest'])
        self.assertEqual(new['manifest']['japaneseIndex'], 1)
        self.assertEqual(new['manifest']['japaneseBucketCount'], 256)
        self.assertEqual(new['manifest']['japaneseDefinitionCount'], 1)
        self.assertEqual(new['manifest']['sources'], old['manifest']['sources'])
        self.assertEqual(new['manifest']['snapshot'], old['manifest']['snapshot'])

        def legacy_files(report, inventory):
            version = report['manifest']['version']
            return {name.removeprefix(version + '/'): value for name, value in inventory['files'].items()
                    if name != 'manifest.json' and not name.startswith(version + '/japanese/')}

        self.assertEqual(legacy_files(old, old_inventory), legacy_files(new, new_inventory))
        self.assertEqual({name.removeprefix(new['manifest']['version'] + '/')
                          for name in new_inventory['files'] if '/japanese/' in name}, ja.FILES)

    def test_json_core_cache_does_not_cache_or_drop_optional_layer(self):
        cache = self.fixture.root / 'core-cache'
        old, _ = self.fixture.build(1, 'core-seed', export_cache=cache)
        new, _ = self.fixture.build(1, 'core-japanese', export_cache=cache, japanese_sources=self.source_dir)
        self.assertFalse(old['export_cache_reuse'])
        self.assertTrue(new['export_cache_reuse'])
        self.assertEqual(new['export_cache_key'], old['export_cache_key'])
        self.assertEqual(new['manifest']['japaneseDefinitionCount'], 1)
        self.assertFalse(any(path.parent.name == 'japanese' for path in cache.rglob('*')))

    def test_allowlist_rejects_missing_extra_and_symlink_japanese_files(self):
        report, _ = self.fixture.build(1, 'allowlist', japanese_sources=self.source_dir)
        root = self.fixture.root / 'allowlist'
        version = root / report['manifest']['version']
        missing = version / 'japanese/entries/255.json'
        content = missing.read_bytes()
        missing.unlink()
        with self.assertRaisesRegex(ValueError, 'missing required'):
            pc.check(root, self.fixture.producer)
        missing.write_bytes(content)
        extra = version / 'japanese/private.csv'
        extra.write_text('private', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'unexpected public file'):
            pc.check(root, self.fixture.producer)
        extra.unlink()
        missing.unlink()
        missing.symlink_to(version / 'japanese/entries/0.json')
        with self.assertRaisesRegex(ValueError, 'symlink'):
            pc.check(root, self.fixture.producer)

    def test_local_api_only_attaches_matching_snapshot_and_keeps_legacy_optional(self):
        report, _ = self.fixture.build(1, 'local', japanese_sources=self.source_dir)
        master = self.fixture.root / 'local-work/master.sqlite'
        legacy = Catalog(master)
        self.assertNotIn('japaneseIndex', legacy.manifest())
        self.assertNotIn('japaneseDefinitions', legacy.detail(1))
        attached = Catalog(master, japanese_catalog=self.fixture.root / 'local')
        self.assertEqual(attached.manifest()['japaneseIndex'], 1)
        self.assertNotIn('japaneseLearning', attached.manifest())
        detail = attached.detail(1)
        self.assertEqual(detail['japaneseStatus'], 'available')
        self.assertEqual(detail['japaneseDefinitions'][0]['status'], 'candidate')
        self.assertNotIn('sense', detail['japaneseDefinitions'][0])
        self.assertNotIn('japaneseLearningNotes', detail)
        self.assertNotIn('japaneseLearningStatus', detail)
        self.assertEqual(attached.detail(2)['japaneseStatus'], 'missing')
        self.assertEqual(attached.detail(2)['japaneseDefinitions'], [])
        self.assertIsNone(attached.detail(99))
        other = self.fixture.root / 'different-master.sqlite'
        shutil.copyfile(master, other)
        with sqlite3.connect(other) as db:
            db.execute("UPDATE metadata SET value=? WHERE key='sha256'", ('0' * 64,))
        with self.assertRaisesRegex(ValueError, 'snapshot'):
            Catalog(other, japanese_catalog=self.fixture.root / 'local')

    def test_source_failure_never_publishes_partial_output(self):
        output = self.fixture.root / 'failed-japanese'
        with patch('scripts.japanese_sources.load_sources', side_effect=ValueError('source checksum mismatch')):
            with self.assertRaisesRegex(ValueError, 'source checksum'):
                pb.build(self.fixture.source, self.fixture.tomoshi,
                         self.fixture.root / 'failed-japanese-work', output,
                         self.fixture.producer, workers=1, expected_entries=5,
                         japanese_sources=self.source_dir)
        self.assertFalse(output.exists())
        self.assertFalse(list(self.fixture.root.glob('catalog-build-*')))
        self.assertFalse(list(self.fixture.root.glob('public-*')))


class JapaneseComparisonGateTests(unittest.TestCase):
    def pair(self, *, existing_paging=False):
        old = {'public_manifest': {'version': 'old', 'entries': 2,
                                   'chineseReferenceCount': 1, 'chineseCandidateCount': 1},
               'public_files': {'manifest.json': {'bytes': 1, 'sha256': 'old-manifest'},
                                'old/entries/1.json': {'bytes': 2, 'sha256': 'entry'},
                                'old/chinese-references.json': {'bytes': 3, 'sha256': 'references'},
                                'old/chinese-supplements.json': {'bytes': 4, 'sha256': 'supplements'}},
               'chinese_references': {'count': 1}, 'chinese_candidates': {'count': 1},
               'chinese_supplements': {'count': 1}}
        if existing_paging:
            old['public_manifest'].update(browseIndex=1, browseBlockSize=960,
                                          chineseIndex=1, chineseBucketCount=64)
        new = copy.deepcopy(old)
        new['public_manifest'].update(version='new', japaneseIndex=1, japaneseBucketCount=256,
                                     japaneseEntryCount=1, japaneseDefinitionCount=1,
                                     japaneseCandidateCount=0, japaneseSupplementCount=0,
                                     japaneseReviewedCount=0)
        new['public_files'] = {key.replace('old/', 'new/'): value for key, value in new['public_files'].items()}
        new['public_files']['manifest.json']['sha256'] = 'new-manifest'
        new['public_files']['new/japanese/index.json'] = {'bytes': 5, 'sha256': 'proved-japanese'}
        new['japanese_verification'] = {'files': ['new/japanese/index.json']}
        return old, new

    def test_japanese_only_extension_preserves_existing_capabilities(self):
        old, new = self.pair(existing_paging=True)
        left, right, _ = comparison.comparison_pair(old, new)
        self.assertEqual(left, right)
        self.assertEqual(left['public_manifest']['browseIndex'], 1)
        self.assertEqual(right['public_manifest']['chineseIndex'], 1)

    def test_japanese_only_proof_cannot_hide_changed_existing_chinese_bytes(self):
        for filename in ('chinese-references.json', 'chinese-supplements.json'):
            with self.subTest(filename=filename):
                old, new = self.pair()
                new['public_files']['new/' + filename]['sha256'] = 'changed'
                with self.assertRaisesRegex(ValueError, 'Chinese public bytes changed'):
                    comparison.comparison_pair(old, new)

    def test_japanese_only_proof_cannot_hide_changed_chinese_evidence(self):
        old, new = self.pair()
        new['chinese_candidates']['count'] += 1
        with self.assertRaisesRegex(ValueError, 'existing Chinese change'):
            comparison.comparison_pair(old, new)

    def test_core_changes_and_unproved_extensions_remain_visible(self):
        for name in ('new/entries/1.json', 'new/japanese/unproved.json'):
            with self.subTest(name=name):
                old, new = self.pair()
                new['public_files'][name] = {'bytes': 20, 'sha256': 'unexpected'}
                left, right, _ = comparison.comparison_pair(old, new)
                self.assertNotEqual(left, right)


if __name__ == '__main__':
    unittest.main()
