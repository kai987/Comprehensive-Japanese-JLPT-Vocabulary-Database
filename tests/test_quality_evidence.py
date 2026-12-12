"""Invented subjects and test-only receipts. No publisher authority is installed."""
from copy import deepcopy
from datetime import date
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts import quality_review as review, quality_evidence as evidence, japanese_layer as ja
from tests.test_example_coverage import entry, sense, core, original, bundle


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.now = date(2026, 1, 10)
        self.source = dict(pos=['副詞', '*', '*', '*'], lemma='甲', conjugationType='*',
                           pronunciation='コー', accentTypes=[0, 1],
                           evidence={'line': 5, 'rowSha256': 'b'*64})
        target = entry(levels=('N5',))
        question = (1, 1, ja.source_hash(target, target['senses'][0]))
        counts, items = review.collect([bundle(target)], set(), {('甲', 'コウ'): [self.source]},
                                     {question: dict(batch='fixture', urls=['https://example.invalid/a'])})
        self.workspace = dict(identity={'inventorySha256': 'a'*64}, items=items,
                              summary={'counts': counts}, pitchSource={'id': 'test'})
        self.register = dict(format='jlpt-quality-triage', schema=1, inventorySha256='a'*64, cases=[])
        for item in items:
            src = {'research': 'validation/sense-examples-fixture.json', 'urls': ['https://example.invalid/a']}
            if item['kind'] == 'pitch':
                src = {'lexicon': 'test', 'lines': [5]}
            self.register['cases'].append(dict(key=item['key'], level='N5', stage='priority', status='pending',
                category='grammar', targetHash=item['targetHash'], evidenceHash=item['evidenceHash'],
                reason='synthetic gap', needed='review', source=src))

    def test_coverage_is_disjoint_and_deduplicated(self):
        e = entry(senses=[sense(i) for i in range(1, 5)])
        e['examples'] = [core(), core(), core(2)]
        groups = [original(e, i, ['短い例。']) for i in [2, 3]]
        counts, _ = review.collect([bundle(e, *zip(*groups))], set(), {}, {})
        for group in ['all', 'N1']:
            c = counts[group]
            self.assertEqual([c[k] for k in ('coreOnly', 'both', 'boundOnly', 'missingExamples')], [1]*4)
            self.assertEqual(c['unreviewedSupplementSenses'], 2)
            self.assertEqual(c['pitchNoPair'], 1)
            self.assertEqual(c['reviewedDefinitionSenses'], 0)

    def test_full_register_rejects_missing_duplicate_stale_or_promoted_cases(self):
        valid = evidence.audit(self.workspace, self.register)
        self.assertEqual(valid['levels']['N5']['priority'], 2)
        check = valid['pitchChecks']['pitch/1'][0]
        self.assertEqual((check['moraCount'], check['permittedSenses'], check['compatibleSenses']), (2, [1], []))
        for changes in [dict(status='approved'), dict(stage='triage'), dict(source={}), dict(level='N2'),
                        dict(reason=''), dict(needed=''), dict(targetHash='f'*64), dict(evidenceHash='0'*64)]:
            bad = deepcopy(self.register)
            bad['cases'][0].update(changes)
            with self.assertRaises(ValueError):
                evidence.audit(self.workspace, bad)
        for cases in [[], self.register['cases']*2]:
            with self.assertRaises(ValueError):
                evidence.audit(self.workspace, dict(self.register, cases=cases))

    def test_pinned_queue_is_bounded(self):
        data = review.strict_json(Path(__file__).resolve().parents[1]/'validation/v2.4.0-evidence.json')
        cases = data['cases']
        self.assertEqual(len(cases), len({r['key'] for r in cases}))
        self.assertEqual({r['status'] for r in cases}, {'pending'})
        for kind, total, priority in [('example', 39, 13), ('pitch', 45, 7)]:
            rows = [r for r in cases if r['key'].startswith(kind+'/')]
            self.assertEqual(len(rows), total)
            self.assertEqual(sum(r['stage'] == 'priority' for r in rows), priority)
        self.assertFalse(evidence.TRUSTED_RECEIPTS)

    def draft(self, index=0):
        item = self.workspace['items'][index]
        pair = item['pairs'][0]
        proposal = dict(pair=pair, ja='合成試験用。', zh='合成测试。')
        scope = None
        if index:
            proposal = dict(pair=pair, pronunciation='コー', accents=[0, 1])
            scope = dict(line=5, rowSha256='b'*64, senses=[1])
        draft = dict(key=item['key'], evidenceHash=item['evidenceHash'], action='propose', reviewer='test only',
                     date='2026-01-01', reason='test', source='synthetic', proposal=proposal)
        decisions = dict(review.envelope(self.workspace), decisions=[draft])
        subject = ja.digest(dict(inventory='a'*64, target=item['targetHash'], decision=ja.digest(draft), pitchSource=scope))
        receipt = dict(role='human-review', subject=subject, decision='approved', authority='synthetic fixture',
                       date='2026-01-02', recordSha256='d'*64)
        permission = dict(receipt, role='publication-rights', decision='permitted', recordSha256='c'*64)
        row = dict(key=draft['key'], decisionHash=ja.digest(draft), pitchSource=scope, review=receipt, permission=permission)
        return decisions, dict(format='jlpt-publication', schema=1, inventorySha256='a'*64, requests=[row])

    def run_preflight(self, decisions, request):
        return evidence.publication(self.workspace, decisions, request, self.now)

    def test_independent_trust_required_even_for_well_formed_claims(self):
        decisions, request = self.draft()
        row = request['requests'][0]
        with self.assertRaisesRegex(ValueError, 'untrusted'):
            self.run_preflight(decisions, request)
        pins = {ja.digest(row['review']), ja.digest(row['permission'])}
        before = deepcopy(self.workspace)
        with patch.object(evidence, 'TRUSTED_RECEIPTS', pins):
            self.assertEqual(self.run_preflight(decisions, request),
                             {'eligibleForEditorialApplication': 1, 'publicationChanges': 0})
            for role in ('permission', 'review'):
                for patch_value in (None, {}, dict(row[role], authority=''), dict(row[role], decision='pending'),
                                    dict(row[role], subject='a'*64), dict(row[role], date='2027-02-01')):
                    with self.assertRaises(ValueError):
                        self.run_preflight(decisions, dict(request, requests=[dict(row, **{role: patch_value})]))
            decisions['decisions'][0]['proposal']['zh'] = '不同的内容'
            with self.assertRaisesRegex(ValueError, 'conflicting'):
                self.run_preflight(decisions, request)
        self.assertEqual(before, self.workspace)

    def test_duplicate_conflict_and_invalid_transitions_fail_closed(self):
        d, r = self.draft()
        with self.assertRaises(ValueError):
            self.run_preflight(d, dict(r, inventorySha256='a'*63))
        with self.assertRaises(ValueError):
            self.run_preflight(d, dict(r, requests=r['requests']*2))
        for replacement in [dict(action='defer', proposal=None), dict(action='accept'), dict(action='publish'),
                            dict(evidenceHash='a'*64), dict(proposal=dict(d['decisions'][0]['proposal'],
                                 pair={'form':'甲','reading':'かぶと'}))]:
            with self.assertRaises(ValueError):
                self.run_preflight(dict(d, decisions=[dict(d['decisions'][0], **replacement)]), r)

    def test_exact_accent_data_still_requires_applicable_grammar_and_receipts(self):
        d, r = self.draft(1)
        row = r['requests'][0]
        with self.assertRaisesRegex(ValueError, 'pitch scope'):
            self.run_preflight(d, r)
        # Only the synthetic test row becomes a noun. Real UniDic input is immutable.
        item = self.workspace['items'][1]
        item['sourceRows'][0]['pos'][0] = '名詞'
        self.assertEqual(list(evidence.pitch_checks(item))[0]['compatibleSenses'], [1])
        with self.assertRaisesRegex(ValueError, 'untrusted'):
            self.run_preflight(d, r)
        for changes in [dict(line=6), dict(rowSha256='c'*64), dict(senses=[2]), dict(senses=[1,1])]:
            spec = dict(row, pitchSource=dict(row['pitchSource'], **changes))
            with self.assertRaisesRegex(ValueError, 'pitch scope'):
                self.run_preflight(d, dict(r, requests=[spec]))
        for changes in [dict(pronunciation='コウ'), dict(accents=[1,0]), dict(accents=[0])]:
            with self.assertRaisesRegex(ValueError, 'pitch scope'):
                evidence._pitch_scope(item, dict(d['decisions'][0]['proposal'], **changes), row['pitchSource'])
        for changes in [dict(pronunciation='コ'), dict(accentTypes=[3]), dict(accentTypes=[0,0])]:
            with self.assertRaises(ValueError):
                list(evidence.pitch_checks(dict(item, sourceRows=[dict(item['sourceRows'][0], **changes)])))
