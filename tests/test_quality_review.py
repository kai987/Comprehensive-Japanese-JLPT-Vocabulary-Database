"""Private review decisions cannot change the published learning layer."""
from datetime import date
from pathlib import Path
import tempfile
import unittest

from scripts import quality_review as review, japanese_layer as ja
from tests.test_example_coverage import entry, sense, core, original, bundle


class QualityReviewTests(unittest.TestCase):
    def setUp(self):
        target = entry(senses=[sense(1), sense(2, restrictions=[{'type': 'stagr', 'value': 'こう'}])],
                       levels=('N2', 'N1', 'N1'))
        target['pairs'].append({'form': '甲', 'reading': 'かぶと'})
        target['readings'].append('かぶと')
        definition, note = original(target, 1, ['甲の例。'])
        self.rows = [bundle(target, [definition], [note]), bundle(entry(2, levels=()))]
        self.question = (1, 2, ja.source_hash(target, target['senses'][1]))
        self.counts, self.items = review.collect(self.rows, set(), {}, {self.question: {'reason': 'check'}})
        self.workspace = {'identity': {'inventorySha256': 'a'*64}, 'items': self.items}

    def decision(self, index=0, **changes):
        row = self.items[index]
        return dict({'key': row['key'], 'action': 'defer', 'reviewer': 'fixture', 'date': '2026-01-01',
                     'reason': 'unresolved', 'source': '', 'evidenceHash': row['evidenceHash'],
                     'proposal': None}, **changes)

    def check(self, *rows, **changes):
        data = {**review.envelope(self.workspace), 'decisions': list(rows), **changes}
        return review.check(self.workspace, data, today=date(2026, 1, 2))

    def test_count_scope_history_and_restrictions(self):
        self.assertEqual([r['key'] for r in self.items], ['example/1/2', 'pitch/1', 'note/1/1'])
        self.assertEqual(self.counts['all'], self.counts['N2'])
        self.assertEqual(self.counts['N1']['readable'], 2)
        self.assertEqual(self.counts['N1']['examples'], 1)
        self.assertEqual(self.items[0]['pairs'], [{'form': '甲', 'reading': 'こう'}])
        self.assertEqual(self.items[0]['question']['reason'], 'check')
        self.assertIsNone(review.collect(self.rows, set(), {}, {})[1][0]['question'])
        self.rows[0][0]['examples'] = [core(2)]
        items = review.collect(self.rows, {1}, {}, {self.question: {'reason': 'check'}})[1]
        self.assertEqual([r['key'] for r in items], ['note/1/1'])

    def test_pitch_scope_and_note_binding(self):
        self.assertEqual(self.items[1]['reason'], 'noPair')
        source = dict(pos=['動詞'], lemma='甲', conjugationType='サ行変格', pronunciation='コー',
                      accentTypes=[0, 1], evidence={'line': 5, 'rowSha256': 'b'*64})
        index = {('甲', 'コウ'): [source], ('甲', 'カブト'): [{**source, 'pronunciation': 'カブト'}]}
        item = review.collect(self.rows, set(), index, {})[1][1]
        self.assertEqual(item['reason'], 'scope')
        self.assertEqual([row['permittedSenses'] for row in item['sourceRows']], [[1, 2], [1]])
        self.assertEqual(item['sourceRows'][0]['accentTypes'], [0, 1])
        index[('甲', 'コウ')] = [{**source, 'accentTypes': [1]}]
        self.assertNotEqual(item['evidenceHash'], review.collect(self.rows, set(), index, {})[1][1]['evidenceHash'])
        self.assertNotEqual(item['evidenceHash'], self.items[1]['evidenceHash'])
        self.rows[0][2][0]['definitionHash'] = 'b'*64
        with self.assertRaises(ValueError):
            review.collect(self.rows, set(), {}, {})

    def test_proposals_and_private_decision_only(self):
        example = dict(pair=self.items[0]['pairs'][0], ja='甲を選ぶ。', zh='选择甲。')
        row = self.decision(action='propose', proposal=example, source='fixture')
        note = self.decision(2, action='accept', source='fixture')
        result = self.check(row, note)
        self.assertEqual((result['checked'], result['pending'], result['publicationChanges']), (2, 1, 0))
        self.assertEqual(self.items[2]['learning']['reviewStatus'], 'unreviewed')
        for patch in [dict(zh='  '), dict(pair=self.items[1]['pairs'][1]), dict(extra=True)]:
            with self.assertRaises(ValueError):
                self.check(dict(row, proposal={**example, **patch}))

    def test_accent_requires_explicit_numbers_and_counts_morae(self):
        proposal = dict(pair=self.items[1]['pairs'][0], pronunciation='きょう', accents=[0, 2])
        row = self.decision(1, action='propose', source='fixture', proposal=proposal)
        self.assertEqual(self.check(row)['checked'], 1)
        for patch in [dict(accents=a) for a in ([], [False], [-1], [2.0], [3], [1, 1])] + [
                dict(pronunciation=p) for p in ('', 'abc', 'ッャ', 'ャ', 'コウシ')]:
            with self.assertRaises(ValueError):
                self.check(dict(row, proposal={**proposal, **patch}))

    def test_loanword_separator_does_not_add_a_mora_or_change_the_pair(self):
        pair = {'form': 'バイ・バイ', 'reading': 'バイ・バイ'}
        self.items[1]['pairs'] = [pair]
        proposal = dict(pair=pair, pronunciation='バイバイ', accents=[4])
        self.assertEqual(self.check(self.decision(1, action='propose', source='fixture',
                                                  proposal=proposal))['checked'], 1)

    def test_journal_is_closed_and_catalog_bound(self):
        row = self.decision()
        for patch in [dict(key='example/9/2'), dict(reviewer=''), dict(source=[]), dict(reason=' '),
                      dict(action='accept'), dict(evidenceHash='b'*64), dict(extra=True), dict(proposal={}),
                      dict(date='2026-01-03'), dict(date='2025-02-29')]:
            with self.assertRaises(ValueError):
                self.check({**row, **patch})
        for patch in [dict(schema=True), dict(inventorySha256='b'*64), dict(decisions=[row, row]), dict(extra=0)]:
            with self.assertRaises(ValueError):
                self.check(**patch)
        with self.assertRaises(ValueError):
            self.check(self.decision(2, action='revise'))

    def test_no_executable_catalog_markup_or_duplicate_fields(self):
        self.assertNotIn('</script><img', review.render({'text': '</script><img src=x>'}))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'test.json'
            path.write_text('{"a":1,"a":2}')
            with self.assertRaises(ValueError):
                review.strict_json(path)
