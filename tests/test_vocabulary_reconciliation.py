"""Fast checks for the V1.17 editorial batch, without Git history or private sources."""
from collections import Counter
import json
from pathlib import Path
import unittest
from urllib.parse import urlsplit

from scripts import chinese_corrections, japanese_layer, japanese_learning


class ReconciliationTests(unittest.TestCase):
    def test_recorded_decisions_match_the_correction_registry(self):
        path = Path(__file__).resolve().parents[1] / 'validation/v1.17.0-chinese-reconciliation.json'
        batch = json.loads(path.read_bytes())
        self.assertEqual((batch['method'], batch['reviewStatus']), ('ai_assisted', 'unreviewed'))
        registry = {(r['id'], r['sourceSense']): r for r in chinese_corrections.load()}
        seen = set()
        for decision in batch['decisions']:
            key = decision['id'], decision['sourceSense']
            self.assertNotIn(key, seen)
            seen.add(key)
            row = registry[key]
            self.assertEqual(row['sourceHash'], decision['sourceHash'])
            self.assertEqual(row['glosses'], decision['after'])
            self.assertNotEqual(decision['before'], decision['proposed'])
            self.assertEqual(decision['before'] == decision['after'], decision['action'] == 'retain')
            if decision['action'] != 'retain':
                self.assertEqual(row['reason'], decision['reason'])
            self.assertTrue(decision['evidence'] and all(urlsplit(url).hostname and
                            urlsplit(url).scheme == 'https' for url in decision['evidence']))
        actions = Counter(r['action'] for r in batch['decisions'])
        self.assertEqual(actions, {'add': 26, 'amend': 4, 'retain': 8})
        self.assertEqual(batch['counts'], {'proposals': 208, 'identical': 208-len(seen), **actions})

    def test_financial_example_and_translation_share_the_same_sense(self):
        def row(path):
            return next(r for r in json.loads(path.read_bytes()) if (r['id'], r['sense']) == (1251900, 5))
        supplement, note = row(japanese_layer.DATA), row(japanese_learning.DATA)
        self.assertEqual(supplement['targetHash'], note['targetHash'])
        self.assertEqual(note['definitionKey'], 'jmdict_ja_supplement:1251900:5')
        self.assertEqual(note['contentHash'], japanese_learning.content_hash(note))
        self.assertEqual(supplement['examples'], [p['ja'] for p in note['exampleTranslations']])
        self.assertIn('先物でつなぐ', supplement['examples'][0])
        self.assertIn('对冲', note['exampleTranslations'][0]['zh'])
        for item in (supplement, note):
            self.assertEqual((item['method'], item['reviewStatus']), ('ai_assisted', 'unreviewed'))
