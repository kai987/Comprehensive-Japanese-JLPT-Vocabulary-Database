import copy
import json
import unittest

from scripts import japanese_review as review
from scripts.japanese_review_priority import PrioritySelection, load_priority
from tests import test_japanese_layer as fixtures

sense = fixtures.sense


def priority_word(eid, form, reading, tier=0):
    return {'id': eid, 'form': form, 'reading': reading, 'tier': tier,
            'reason': 'Explicit public learning priority', 'sourceUrl': 'https://example.org/public-word'}


def priority(*words):
    return {'schema': 1, 'title': 'Public fixture priorities', 'words': list(words)}


class PriorityQueueTests(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.JapaneseLayerIntegrationTests(methodName='runTest')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.catalog, self.root = fixture.catalog, fixture.root
        self.later = {'id': 511, 'forms': ['丙'], 'readings': ['へい'],
                      'pairs': [{'form': '丙', 'reading': 'へい'}], 'senses': [sense(1, 'third item')]}
        self.n1 = {'id': 2, 'forms': ['丁'], 'readings': ['てい'],
                   'pairs': [{'form': '丁', 'reading': 'てい'}], 'senses': [sense(1, 'fourth item')],
                   'levels': [{'source': 'community fixture', 'level': 'N1'}]}
        for entry in (self.n1, self.later):
            (self.root / 'entries' / f'{entry["id"] % 1024}.json').write_text(json.dumps([entry]), encoding='utf-8')

    def test_late_bucket_priority_is_not_lost_to_early_candidate_limit(self):
        before = review.queue(self.catalog, limit=1)
        self.assertEqual((before['items'][0]['id'], before['items'][0]['kind']), (1, 'candidates'))
        report = review.queue(self.catalog, limit=1, priority=priority(priority_word(511, '丙', 'へい')))
        self.assertEqual((report['items'][0]['id'], report['items'][0]['kind']), (511, 'missing'))
        self.assertEqual(report['counts'], before['counts'])
        self.assertEqual(report['items'][0]['priority']['tier'], 0)
        self.assertEqual(report['items'][0]['draft']['reviewStatus'], 'unreviewed')
        self.assertEqual(report['selection']['matchedPriorityWords'], 1)
        self.assertNotIn('selection', before)

    def test_public_lesson_priority_precedes_community_level_and_reports_wrong_pairs(self):
        words = priority(priority_word(511, '丙', 'へい', 1), priority_word(1, '甲', 'wrong-reading'))
        report = review.queue(self.catalog, limit=10, priority=words, prefer_level='N1')
        self.assertEqual([row['id'] for row in report['items'][:2]], [511, 2])
        self.assertEqual(report['selection']['unmatchedPriorityWords'], [words['words'][1]])
        only = review.queue(self.catalog, limit=10, priority=words, only_priority=True)
        self.assertEqual([row['id'] for row in only['items']], [511])
        self.assertEqual(only['counts'], report['counts'])

    def test_priority_is_deterministic_across_bucket_iteration_order(self):
        from unittest.mock import patch
        _, manifest = review.catalog_root(self.catalog)
        entries = list(review.iter_entries(self.root))
        words = priority(priority_word(511, '丙', 'へい'), priority_word(2, '丁', 'てい', 1))
        expected = review.queue(self.catalog, priority=words, prefer_level='N1', limit=3)
        with patch.object(review, 'catalog_root', return_value=(self.root, manifest)), \
                patch.object(review, 'iter_entries', return_value=iter(reversed(entries))):
            self.assertEqual(review.queue(self.catalog, priority=words, prefer_level='N1', limit=3), expected)

    def test_priority_cannot_escape_a_target_or_source_pair_scope(self):
        entry = copy.deepcopy(self.later)
        entry['pairs'].append({'form': '別', 'reading': 'べつ'})
        entry['senses'].append(sense(2, 'restricted', restrictions=[{'type': 'stagk', 'value': '別'}]))
        selection = PrioritySelection(priority(priority_word(511, '丙', 'へい')), only_priority=True)
        selection.observe(entry)
        selection.offer(entry, {'kind': 'missing', 'id': 511, 'sense': 2}, 5)
        selection.offer(entry, {'kind': 'unreviewed', 'id': 511,
                               'source': {'key': 'fixture:other', 'pairs': [{'form': '別', 'reading': 'べつ'}]}}, 5)
        self.assertEqual(selection.items(), [])
        selection.offer(entry, {'kind': 'missing', 'id': 511, 'sense': 1}, 5)
        self.assertEqual([item['sense'] for item in selection.items()], [1])

    def test_document_rejects_duplicates_invalid_tiers_and_non_https_links(self):
        word = priority_word(1, '甲', 'こう')
        for value in (priority(word, word), priority({**word, 'tier': True}),
                      priority({**word, 'tier': 3}), priority({**word, 'sourceUrl': 'javascript:alert(1)'}),
                      priority({**word, 'id': True}), priority()):
            with self.subTest(value=value), self.assertRaises(ValueError):
                load_priority(value)
        with self.assertRaises(ValueError):
            review.queue(self.catalog, only_priority=True)
        with self.assertRaises(ValueError):
            review.queue(self.catalog, prefer_level='official-N1')


if __name__ == '__main__':
    unittest.main()
