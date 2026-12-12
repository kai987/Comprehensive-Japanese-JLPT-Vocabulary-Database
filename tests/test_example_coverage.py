"""Synthetic cases for missing-example denominators, scope and local queues."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from scripts import example_coverage as coverage, japanese_layer as ja, public_catalog
from tests.test_japanese_layer import sense
from tests.test_japanese_learning import learning_row
from tests.test_japanese_review_priority import priority, priority_word
from tests import test_public_catalog as public_fixtures


def entry(eid=1, senses=None, levels=('N1',)):
    return {'id': eid, 'forms': ['甲'], 'readings': ['こう'],
            'pairs': [{'form': '甲', 'reading': 'こう'}],
            'senses': senses if senses is not None else [sense()],
            'levels': [{'source': 'synthetic community', 'level': level} for level in levels]}


def original(target, no, examples):
    row = {'id': target['id'], 'sense': no, 'targetHash': ja.source_hash(target, target['senses'][no - 1]),
           'text': '合成テストの説明。', 'examples': examples, 'method': 'ai_assisted', 'reviewStatus': 'unreviewed'}
    definition = ja.apply_editorial(target, [], [row])[0]
    return definition, learning_row(target, row, definition)


def core(no=1, text='甲を選ぶ。'):
    return {'sense': no, 'ja': text, 'en': 'Choose the synthetic item.', 'source_type': 'fixture',
            'source_id': '1', 'target': '甲'}


def bundle(target, definitions=(), notes=(), supplements=(), references=()):
    return target, definitions, notes, supplements, references


class ExampleCoverageTests(unittest.TestCase):
    def test_count_senses_not_entries_or_repeated_sentences(self):
        target = entry(senses=[sense(1), sense(2), sense(3)])
        target['examples'] = [core(1), core(1), core(2)]
        definition, note = original(target, 2, ['甲について確認する。'])
        reference = {'status': 'reference', 'text': 'Reference', 'examples': ['他の語を使う。']}
        candidate = {'status': 'candidate', 'sense': 3, 'text': 'Candidate', 'examples': ['別の例。']}
        report, queue = coverage.measure([bundle(target, [definition, reference, candidate], [note])], queue_limit=10)
        counts = report['counts']['all']
        self.assertEqual(counts['entriesWithCoreExamples'], 1)
        self.assertEqual(counts['coreExampleRecords'], 3)
        self.assertEqual(counts['coreExampleSenses'], 2)
        self.assertEqual(counts['boundJapaneseExampleSenses'], 1)
        self.assertEqual(counts['readableSensesWithExamples'], 2)
        self.assertEqual(counts['readableSensesWithoutExamples'], 1)
        self.assertEqual(counts['bilingualLearningExampleSenses'], 1)
        self.assertEqual(counts['unalignedJapaneseExampleRecordsExcluded'], 2)
        self.assertEqual([row['sense'] for row in queue['items']], [3])

    def test_language_specific_readability_and_display_are_separate(self):
        target = entry(senses=[sense(1), sense(2, ''), sense(3, ''), sense(4, '')])
        target['translations'] = [{'master_sense': 3, 'glosses': [{'text': '只在中文侧层可读。'}]}]
        definition, note = original(target, 2, ['甲の例を確認する。'])
        rows = [bundle(target, [definition], [note])]
        ja_counts = coverage.measure(rows, language='ja')[0]['counts']['all']
        zh_counts = coverage.measure(rows, language='zh')[0]['counts']['all']
        en_counts = coverage.measure(rows, language='en')[0]['counts']['all']
        self.assertEqual((ja_counts['structuralSenses'], ja_counts['readableSenses'], ja_counts['hiddenSenses']), (4, 3, 1))
        self.assertEqual((zh_counts['readableSenses'], zh_counts['readableSensesWithDisplayedExamples']), (3, 1))
        self.assertEqual((en_counts['readableSenses'], en_counts['hiddenSenses']), (1, 3))
        self.assertEqual(en_counts['boundJapaneseExampleSenses'], 1)
        self.assertEqual(en_counts['readableSensesWithDisplayedExamples'], 0)
        self.assertEqual(ja_counts['readableSensesWithoutExamples'], 2)

    def test_japanese_examples_without_learning_are_available_but_hidden_in_chinese(self):
        target = entry()
        definition, _ = original(target, 1, ['甲の例。'])
        counts = coverage.measure([bundle(target, [definition])], language='zh')[0]['counts']['all']
        self.assertEqual(counts['readableSensesWithExamples'], 1)
        self.assertEqual(counts['readableSensesWithoutDisplayedExamples'], 1)
        self.assertEqual(counts['bilingualLearningExampleSenses'], 0)

    def test_blank_examples_and_opaque_senses_do_not_inflate_coverage_or_queue(self):
        target = entry(senses=[sense(1), sense(2, ''), sense(3, '')])
        target['examples'] = [core(1, ' \n\t'), core(2)]
        report, queue = coverage.measure([bundle(target)], queue_limit=5)
        counts = report['counts']['all']
        self.assertEqual((counts['structuralSenses'], counts['readableSenses'], counts['coreExampleSenses']), (3, 2, 1))
        self.assertEqual([item['sense'] for item in queue['items']], [1])
        self.assertEqual(counts['bilingualLearningExamplePairs'], 0)

    def test_chinese_candidates_do_not_supply_examples_and_respect_reserved_placement(self):
        target = entry(senses=[sense(1, 'first meaning'), sense(2, '')])
        reference = {'sourceSense': 1, 'status': 'unmatched', 'glosses': ['合成中文'],
                     'candidate': {'sense': 1, 'method': 'normalized_equal', 'sharedGlosses': ['first meaning']}}
        self.assertEqual(coverage.visible_chinese(target, references=[reference]), {1})
        self.assertEqual(coverage.visible_chinese(target, references=[reference, copy.deepcopy(reference)]), set())
        target['senses'][0]['notes'] = ['&kyu;']
        self.assertEqual(coverage.visible_chinese(target, references=[reference]), set())
        report, queue = coverage.measure([bundle(target, references=[reference])], queue_limit=5)
        self.assertEqual(report['counts']['all']['readableSensesWithoutExamples'], 1)
        self.assertEqual(queue['selected'], 1)

    def test_level_filter_only_changes_queue_and_deduplicates_multiple_level_tags(self):
        first = entry(1, levels=('N1', 'N1', 'N2'))
        second = entry(2, levels=('N3',))
        third = entry(3, levels=())
        rows = [bundle(first), bundle(second), bundle(third)]
        report, queue = coverage.measure(rows, queue_limit=10, levels=('N1',))
        counts = report['counts']
        self.assertEqual(counts['all']['entries'], 3)
        self.assertEqual([counts[level]['entries'] for level in ('N1', 'N2', 'N3', 'untagged')], [1, 1, 1, 1])
        self.assertEqual([item['id'] for item in queue['items']], [1])
        self.assertEqual(counts, coverage.measure(rows, queue_limit=1, levels=('N3',))[0]['counts'])

    def test_priority_queue_is_order_independent_and_restriction_bound(self):
        restricted = entry(513, senses=[sense(1), sense(2, pos=[], restrictions=[{'type': 'stagk', 'value': '乙'}])])
        restricted['forms'].append('乙')
        restricted['readings'].append('おつ')
        restricted['pairs'].append({'form': '乙', 'reading': 'おつ'})
        earlier = entry(1)
        words = priority(priority_word(513, '甲', 'こう'))
        rows = [bundle(earlier), bundle(restricted)]
        report, queue = coverage.measure(rows, queue_limit=1, priority=words, only_priority=True)
        self.assertEqual([(row['id'], row['sense']) for row in queue['items']], [(513, 1)])
        self.assertEqual((report, queue), coverage.measure(reversed(rows), queue_limit=1, priority=words, only_priority=True))
        full = coverage.measure(rows, queue_limit=10)[1]
        limited = next(row for row in full['items'] if row['id'] == 513 and row['sense'] == 2)
        self.assertEqual(limited['pairs'], [{'form': '乙', 'reading': 'おつ'}])
        self.assertEqual(limited['target']['sense']['pos'], ['n'])
        self.assertEqual(limited['targetHash'], ja.source_hash(restricted, restricted['senses'][1]))
        self.assertEqual(limited['draft']['targetHash'], limited['targetHash'])
        self.assertEqual(limited['draft']['reviewStatus'], 'unreviewed')

    def test_aggregate_never_leaks_priority_words_or_dictionary_context(self):
        target = entry(senses=[sense(1, 'PRIVATE_SYNTHETIC_GLOSS')])
        target['forms'] = ['PRIVATE_SYNTHETIC_FORM']
        target['pairs'] = [{'form': 'PRIVATE_SYNTHETIC_FORM', 'reading': 'こう'}]
        words = priority(priority_word(1, 'PRIVATE_SYNTHETIC_FORM', 'こう'), priority_word(88, 'PRIVATE_UNMATCHED_FORM', 'reading'))
        report, queue = coverage.measure([bundle(target)], queue_limit=10, priority=words)
        self.assertNotIn('PRIVATE_', json.dumps(report))
        self.assertIn('PRIVATE_SYNTHETIC_GLOSS', json.dumps(queue))
        self.assertEqual(report['selection']['unmatchedPriorityWordCount'], 1)

    def test_no_default_queue_and_zero_denominator_is_not_perfect_coverage(self):
        report, queue = coverage.measure([bundle(entry())])
        self.assertEqual(queue['items'], [])
        self.assertIsNone(report['counts']['N5']['readableExampleCoveragePercent'])
        self.assertEqual(report['counts']['N1']['readableExampleCoveragePercent'], 0)

    def test_invalid_sense_identity_and_queue_options_fail(self):
        target = entry()
        target['examples'] = [core(999)]
        with self.assertRaisesRegex(ValueError, 'unknown sense'):
            coverage.measure([bundle(target)])
        for changes in ({'language': 'fr'}, {'queue_limit': True}, {'queue_limit': -1}, {'queue_limit': 5001},
                        {'levels': ['official-N1']}, {'only_priority': True}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                coverage.measure([], **changes)

    def test_queue_cannot_be_written_into_public_report_directories(self):
        checkout = Path(coverage.__file__).resolve().parents[1]
        with self.assertRaisesRegex(ValueError, 'outside the checkout'):
            coverage.private_queue_path(checkout / 'validation/example-queue.json')
        self.assertEqual(coverage.private_queue_path(checkout / 'data/private/queue.json'), checkout / 'data/private/queue.json')
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(coverage.private_queue_path(Path(tmp) / 'queue.json'), Path(tmp).resolve() / 'queue.json')


class SealedCoverageTests(unittest.TestCase):
    def setUp(self):
        fixture = public_fixtures.PublicCatalogTests(methodName='runTest')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture = fixture
        target = entry(senses=[sense(1, pos=[]), sense(2, pos=[])])
        target['forms'], target['readings'] = ['紙'], ['かみ']
        target['pairs'] = [{'form': '紙', 'reading': 'かみ'}]
        target['translations'] = [{'master_sense': 1, 'glosses': [{'text': '纸（合成测试）'}]}]
        target['examples'] = [core(1)]
        fixture.write(fixture.version + '/entries/1.json', [target])
        fixture.m['created'] = '2001-01-01'
        fixture.write('manifest.json', fixture.m)
        self.lock = {'schema': 1, 'kind': 'source-pair', 'created': '2001-01-01', 'files': {
            'JMdict_NG.gz': {'sha256': fixture.m['snapshot'], 'bytes': 1},
            'JMdict_e_NG_examp.gz': {'sha256': 'e' * 64, 'bytes': 1}}}
        self.lock_path = fixture.root.parent / 'frozen.json'
        self.lock_path.write_text(json.dumps(self.lock), encoding='utf-8')
        public_catalog.seal(fixture.root, fixture.producer, frozen=self.lock)

    def test_frozen_source_lock_preserves_inventory_verification(self):
        fixture = self.fixture
        report, queue = coverage.audit(fixture.root, frozen_lock=self.lock_path, queue_limit=5)
        self.assertEqual(report['counts']['all']['readableSensesWithoutExamples'], 1)
        self.assertEqual(report['manifestSourceExampleEntries'], 1)
        self.assertEqual(queue['selected'], 1)
        self.assertEqual(report, coverage.audit(fixture.root / fixture.version, frozen_lock=self.lock_path, queue_limit=5)[0])
        with self.assertRaisesRegex(ValueError, 'stale'):
            coverage.audit(fixture.root)
        fixture.write(fixture.version + '/entries/1.json', [])
        with self.assertRaisesRegex(ValueError, 'checksum'):
            coverage.audit(fixture.root, frozen_lock=self.lock_path)

    def test_wrong_frozen_snapshot_is_rejected(self):
        changed = copy.deepcopy(self.lock)
        changed['files']['JMdict_NG.gz']['sha256'] = 'f' * 64
        self.lock_path.write_text(json.dumps(changed), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'snapshot/date'):
            coverage.audit(self.fixture.root, frozen_lock=self.lock_path)


if __name__ == '__main__':
    unittest.main()
