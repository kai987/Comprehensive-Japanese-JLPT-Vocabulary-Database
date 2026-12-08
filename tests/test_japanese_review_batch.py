"""Synthetic contract cases for review state, stale evidence and HTML safety.

These tests validate tooling behavior, not human-reviewed Japanese accuracy.
"""
import json
import tempfile
import unittest
from copy import deepcopy
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

from scripts import chinese_supplements as chinese
from scripts import japanese_layer as ja, japanese_review as review
from scripts import japanese_review_batch as batch


class Elements(HTMLParser):
    def __init__(self):
        super().__init__()
        self.elements = []

    def handle_starttag(self, tag, attrs):
        self.elements.append((tag, dict(attrs)))


class JapaneseReviewBatchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.catalog = Path(self.temp.name) / 'public'
        self.version = 'a' * 20
        self.root = self.catalog / self.version
        self.entry = {
            'id': 1, 'forms': ['甲'], 'readings': ['こう'],
            'pairs': [{'form': '甲', 'reading': 'こう'}],
            'senses': [
                {'id': 1, 'glosses': [{'lang': 'eng', 'text': 'shared meaning', 'kind': None}],
                 'pos': ['n'], 'restrictions': [], 'notes': []},
                {'id': 2, 'glosses': [{'lang': 'eng', 'text': 'another meaning', 'kind': None}],
                 'pos': [], 'restrictions': [], 'notes': []},
            ],
            'translations': [{'master_sense': 1, 'glosses': [{'text': '原始中文'}],
                              'review_status': 'source_unreviewed'}],
            'examples': [{'sense': 1, 'source_type': 'tat', 'source_id': '1',
                          'ja': '甲の例文。', 'en': 'An example.', 'target': '甲'}],
            'notes': [{'id': 1, 'source_table': 'cn_contrast', 'source_key': '1',
                       'locale': 'zh', 'data': {'summary': '源用法说明'}, 'review_status': 'source_unreviewed'}],
        }
        self.raw = {'source': 'wordnet', 'sourceEntry': 'test', 'sourceSense': 'test-sense',
                    'text': '出典の日本語説明。', 'examples': ['出典の日本語例文。'],
                    'pairs': [{'form': '甲', 'reading': 'こう'}], 'pos': ['n'],
                    'englishGlosses': ['shared meaning'], 'englishDefinitions': ['Source definition.']}
        self.credits = [dict(ja.SUPPLEMENT_CREDIT, id=key, name=key)
                        for key in ('wordnet', 'wordnet_english', 'verb_handbook', 'jmdict_ja_supplement')]
        self.refs = [{'id': 1, 'references': [{'sourceSense': 3, 'status': 'unmatched',
                                            'glosses': ['未对应的中文参考']}]}]
        self.chinese_text = '中文原创补充'
        self.publish()

    def write(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')

    def publish(self):
        values = []
        if self.entry is not None:
            self.write(self.root / 'entries/1.json', self.entry and [self.entry])
            if self.raw is not None:
                original = deepcopy(self.raw)
                original['sourceHash'] = ja.digest(original)
                values = ja.match_entry(self.entry, [original], ja._source_records([original]))
        else:
            (self.root / 'entries/1.json').unlink(missing_ok=True)
        index = []
        for bucket in range(256):
            records = [{'id': 1, 'definitions': values}] if bucket == 1 and values else []
            self.write(self.root / 'japanese/entries' / f'{bucket}.json', records)
            index.append([bucket, len(records), len(values) if records else 0])
        self.write(self.root / 'japanese/index.json', index)
        self.write(self.root / 'japanese/sources.json', self.credits)
        supplements = []
        if self.entry is not None:
            sense = next((s for s in self.entry['senses'] if s['id'] == 2), None)
            if sense is not None:
                supplements = [{'id': 1, 'sense': 2,
                                'sourceHash': chinese.source_hash(1, chinese.source_of(self.entry, sense)),
                                'glosses': [self.chinese_text], 'source': 'JMdict',
                                'method': 'ai_assisted', 'reviewStatus': 'unreviewed'}]
        self.write(self.root / 'chinese-supplements.json', supplements)
        self.write(self.root / 'chinese-references.json', self.refs if self.entry is not None else [])
        self.manifest = {'mode': 'public', 'version': self.version, 'snapshot': 'f' * 64, 'japaneseIndex': 1,
                         'japaneseBucketCount': 256, 'japaneseEntryCount': int(bool(values)),
                         'japaneseDefinitionCount': len(values),
                         'japaneseCandidateCount': sum(d['status'] == 'candidate' for d in values),
                         'japaneseSupplementCount': 0, 'japaneseReviewedCount': 0,
                         'chineseReferenceCount': len(self.refs) if self.entry is not None else 0,
                         'chineseSupplementCount': len(supplements)}
        self.write(self.catalog / 'manifest.json', self.manifest)

    def make_batch(self, kind='all'):
        return batch.create_batch(self.catalog, review.queue(self.catalog, kind=kind), batch_id='synthetic-001')

    def missing_item(self, value, sense=2):
        return next(item for item in value['items']
                    if item['queueItem']['kind'] == 'missing' and item['queueItem']['sense'] == sense)

    def draft(self, sense=2):
        target = next(row for row in self.entry['senses'] if row['id'] == sense)
        return {'id': 1, 'sense': sense, 'targetHash': ja.source_hash(self.entry, target),
                'text': 'プロジェクトで書いた説明。', 'examples': ['独自の例文。']}

    def priority(self, text='公开课词'):
        return {'schema': 1, 'title': text, 'words': [
            {'id': 1, 'form': '甲', 'reading': 'こう', 'tier': 1,
             'reason': text, 'sourceUrl': 'https://example.org/lesson'}]}

    def test_legacy_queue_freezes_distinct_tasks_and_deduplicates_context(self):
        queue = review.queue(self.catalog)
        before = deepcopy(queue)
        value = batch.create_batch(self.catalog, queue, batch_id='synthetic-001')
        self.assertEqual(queue, before)
        self.assertEqual(value, batch.create_batch(self.catalog, queue, batch_id='synthetic-001'))
        self.assertEqual(len(value['contexts']), 1)
        self.assertEqual([i['queueItem']['kind'] for i in value['items']], ['candidates', 'missing', 'missing'])
        self.assertTrue(all(i['decision'] == 'pending' and i['draft'] is None for i in value['items']))
        self.assertEqual(value['contexts']['1']['chineseSupplements'][0]['glosses'], ['中文原创补充'])
        self.assertEqual(batch.recheck_batch(self.catalog, value)['counts'], {'current': 3, 'stale': 0, 'missing': 0})
        with patch.object(batch, '_validate_context', wraps=batch._validate_context) as validate:
            batch._validate_batch(value)
        validate.assert_called_once()

    def test_public_selection_reasons_are_metadata_not_approval(self):
        queue = review.queue(self.catalog, priority=self.priority(), prefer_level='N1')
        value = batch.create_batch(self.catalog, queue, batch_id='public-priority')
        self.assertEqual(value['queue']['selection'], queue['selection'])
        self.assertEqual(value['items'][0]['queueItem']['priority'], queue['items'][0]['priority'])
        self.assertEqual(value['items'][0]['decision'], 'pending')
        self.assertEqual(value['items'][0]['queueItem']['source']['reviewStatus'], 'unreviewed')

    def test_draft_calls_existing_check_and_records_history_without_mutating_input(self):
        value = self.make_batch()
        before = deepcopy(value)
        item = self.missing_item(value)
        with patch.object(review, 'check', wraps=review.check) as check:
            changed = batch.record_decision(self.catalog, value, item['itemId'], decision='drafted',
                                             note='工具草案，未人工审校', draft=self.draft())
        check.assert_called_once()
        self.assertEqual(value, before)
        result = next(i for i in changed['items'] if i['itemId'] == item['itemId'])
        self.assertEqual(result['draft']['method'], 'ai_assisted')
        self.assertEqual(result['draft']['reviewStatus'], 'unreviewed')
        self.assertNotIn('reviewer', result['draft'])
        self.assertEqual(result['fingerprints'], item['fingerprints'])
        self.assertEqual(len(result['history']), 1)
        deferred = batch.record_decision(self.catalog, changed, item['itemId'], decision='deferred', note='保留草案历史')
        stored = next(i for i in deferred['items'] if i['itemId'] == item['itemId'])
        self.assertIsNone(stored['draft'])
        self.assertEqual(stored['history'][0]['draft']['text'], self.draft()['text'])

    def test_invalid_cross_target_and_human_approval_drafts_are_rejected(self):
        value = self.make_batch()
        item = self.missing_item(value)
        bad = [dict(self.draft(), targetHash='0' * 64), dict(self.draft(), text=''),
               dict(self.draft(), id=2), dict(self.draft(), sense=1),
               dict(self.draft(), reviewStatus='reviewed', reviewer='Invented human', reviewDate='2026-12-09'),
               dict(self.draft(), reviewer='Invented human')]
        for draft in bad:
            with self.subTest(draft=draft), self.assertRaises(ValueError):
                batch.record_decision(self.catalog, value, item['itemId'], decision='drafted', draft=draft)
        with self.assertRaisesRegex(ValueError, 'only drafted'):
            batch.record_decision(self.catalog, value, item['itemId'], decision='ambiguous', draft=self.draft())

    def test_atomic_multiple_decisions_load_context_and_check_all_drafts_once(self):
        value = self.make_batch()
        before = deepcopy(value)
        updates = [
            {'itemId': self.missing_item(value, 2)['itemId'], 'decision': 'drafted', 'draft': self.draft(2)},
            {'itemId': value['items'][0]['itemId'], 'decision': 'ambiguous', 'note': '保留来源候选'},
            {'itemId': self.missing_item(value, 1)['itemId'], 'decision': 'drafted', 'draft': self.draft(1)},
        ]
        original_updates = deepcopy(updates)
        with patch.object(batch, '_load_contexts', wraps=batch._load_contexts) as load, \
                patch.object(review, 'check', wraps=review.check) as check:
            changed = batch.record_decisions(self.catalog, value, updates)
        load.assert_called_once()
        check.assert_called_once_with(self.catalog, [self.draft(2), self.draft(1)])
        self.assertEqual(value, before)
        self.assertEqual(updates, original_updates)
        self.assertNotEqual(changed['batchHash'], before['batchHash'])
        by_id = {item['itemId']: item for item in changed['items']}
        for update in updates:
            item = by_id[update['itemId']]
            original = next(row for row in before['items'] if row['itemId'] == item['itemId'])
            self.assertEqual(item['decision'], update['decision'])
            self.assertEqual(item['note'], update.get('note', ''))
            self.assertEqual(item['fingerprints'], original['fingerprints'])
            self.assertEqual(len(item['history']), 1)
            if item['draft']:
                self.assertEqual(item['draft']['sense'], update['draft']['sense'])
                self.assertEqual(item['draft']['reviewStatus'], 'unreviewed')
                self.assertNotIn('reviewer', item['draft'])

    def test_atomic_multiple_decisions_reject_any_invalid_update_without_partial_progress(self):
        value = self.make_batch()
        before = deepcopy(value)
        first = {'itemId': self.missing_item(value, 1)['itemId'],
                 'decision': 'drafted', 'draft': self.draft(1)}
        second = {'itemId': self.missing_item(value, 2)['itemId'],
                  'decision': 'drafted', 'draft': self.draft(2)}
        bad_updates = [
            [first, dict(second, draft=dict(self.draft(2), targetHash='0' * 64))],
            [first, dict(second, draft=dict(self.draft(2), id=2))],
            [first, dict(second, draft=self.draft(1))],
            [first, dict(second, draft=dict(self.draft(2), reviewer='Invented human'))],
            [first, dict(second, draft=dict(self.draft(2), reviewStatus='reviewed',
                                           reviewer='Invented human', reviewDate='2026-12-09'))],
            [first, dict(second, reviewer='Invented human')],
            [first, dict(second, decision='ambiguous')],
            [first, dict(second, itemId='f' * 64)],
            [first, dict(first, decision='deferred', draft=None)],
            [first, dict(second, itemId=value['items'][0]['itemId'], draft=self.draft(1))],
            [],
        ]
        for updates in bad_updates:
            with self.subTest(updates=updates):
                original_updates = deepcopy(updates)
                with self.assertRaises(ValueError):
                    batch.record_decisions(self.catalog, value, updates)
                self.assertEqual(value, before)
                self.assertEqual(updates, original_updates)
        self.raw['text'] += '更新。'
        self.publish()
        with self.assertRaisesRegex(ValueError, 'stale or missing'):
            batch.record_decisions(self.catalog, value, [first, second])
        self.assertEqual(value, before)

    def test_multiple_candidate_targets_are_not_auto_resolved(self):
        self.entry['senses'][1]['glosses'][0]['text'] = 'shared meaning'
        self.publish()
        value = self.make_batch(kind='candidates')
        item = value['items'][0]
        self.assertEqual(item['targetSenses'], [1, 2])
        self.assertIsNone(item['queueItem']['draft']['sense'])
        changed = batch.record_decision(self.catalog, value, item['itemId'], decision='ambiguous', note='保留两个候选')
        self.assertEqual(changed['items'][0]['decision'], 'ambiguous')
        self.assertIsNone(changed['items'][0]['draft'])
        with self.assertRaises(ValueError):
            batch.record_decision(self.catalog, value, item['itemId'], decision='drafted',
                                  draft={**item['queueItem']['draft'], 'sense': 1,
                                         'targetHash': ja.source_hash(self.entry, self.entry['senses'][0])})

    def test_changed_source_invalidates_processed_decision_without_rebasing(self):
        value = self.make_batch(kind='candidates')
        value = batch.record_decision(self.catalog, value, value['items'][0]['itemId'], decision='ambiguous')
        before = deepcopy(value)
        self.raw['text'] = '更新された出典説明。'
        self.publish()
        report = batch.recheck_batch(self.catalog, value)
        finding = report['items'][0]
        self.assertEqual(finding['status'], 'stale')
        self.assertIn('sourceHash', finding['changed'])
        self.assertFalse(finding['decisionAppliesToCurrentEvidence'])
        self.assertEqual(value, before)
        self.assertEqual(finding['original'], value['items'][0]['fingerprints'])
        with self.assertRaisesRegex(ValueError, 'stale or missing'):
            batch.record_decision(self.catalog, value, value['items'][0]['itemId'], decision='deferred')
        refreshed = self.make_batch(kind='candidates')
        self.assertEqual(refreshed['items'][0]['itemId'], value['items'][0]['itemId'])
        self.assertEqual(refreshed['items'][0]['decision'], 'pending')

    def test_changed_target_inherited_pos_and_restrictions_are_detected(self):
        value = self.make_batch(kind='missing')
        self.entry['senses'][0]['pos'] = ['n', 'n-adv']
        self.entry['senses'][1]['restrictions'] = [{'type': 'stagr', 'value': 'こう'}]
        self.publish()
        report = batch.recheck_batch(self.catalog, value)
        item = self.missing_item(value)
        finding = next(r for r in report['items'] if r['itemId'] == item['itemId'])
        self.assertEqual(finding['status'], 'stale')
        self.assertIn('targetHash:2', finding['changed'])
        html = batch.render_report(self.catalog, value)
        self.assertIn('n-adv', html)
        self.assertIn('stagr', html)
        self.assertIn('导出时冻结的原始上下文', html)

    def test_chinese_examples_and_usage_notes_are_part_of_context_fingerprint(self):
        for field in ('references', 'supplements', 'translations', 'examples', 'notes'):
            with self.subTest(field=field):
                value = self.make_batch(kind='candidates')
                original = value['items'][0]['fingerprints']
                if field == 'references': self.refs[0]['references'][0]['glosses'].append('新增源译文')
                elif field == 'supplements': self.chinese_text += '，调整说明'
                elif field == 'translations': self.entry['translations'][0]['glosses'][0]['text'] += '，更改'
                elif field == 'examples': self.entry['examples'][0]['en'] += ' Changed.'
                else: self.entry['notes'][0]['data']['summary'] += '，新增区别'
                self.publish()
                finding = batch.recheck_batch(self.catalog, value)['items'][0]
                self.assertEqual(finding['status'], 'stale')
                self.assertEqual(finding['changed'], ['contextHash'])
                self.assertEqual(finding['current']['sourceHash'], original['sourceHash'])
                self.assertEqual(finding['current']['targetHashes'], original['targetHashes'])

    def test_missing_source_target_and_entry_are_distinct_findings(self):
        value = self.make_batch()
        self.raw = None
        self.publish()
        findings = batch.recheck_batch(self.catalog, value)['items']
        self.assertIn('source_missing', findings[0]['changed'])
        self.assertEqual(findings[0]['status'], 'missing')
        self.entry['senses'] = [self.entry['senses'][0]]
        self.publish()
        findings = batch.recheck_batch(self.catalog, value)['items']
        self.assertTrue(any('target_missing:2' in row['changed'] for row in findings))
        self.entry = None
        self.publish()
        findings = batch.recheck_batch(self.catalog, value)['items']
        self.assertTrue(all(row['status'] == 'missing' and row['changed'] == ['entry_missing'] for row in findings))
        self.assertIn('出典の日本語説明。', batch.render_report(self.catalog, value))

    def test_old_queue_cannot_be_stamped_with_new_source_or_target_fingerprints(self):
        old = review.queue(self.catalog)
        self.raw['text'] += '変更。'
        self.publish()
        with self.assertRaisesRegex(ValueError, 'source changed'):
            batch.create_batch(self.catalog, old, batch_id='stale-queue')
        queue = review.queue(self.catalog, kind='missing')
        queue['items'][0]['target']['sense']['glosses'][0]['text'] = 'invented'
        with self.assertRaisesRegex(ValueError, 'target changed'):
            batch.create_batch(self.catalog, queue, batch_id='stale-target')

    def test_changed_catalog_version_alone_does_not_invalidate_identical_context(self):
        value = self.make_batch()
        old = self.root
        self.version = 'b' * 20
        self.root = self.catalog / self.version
        old.rename(self.root)
        self.publish()
        report = batch.recheck_batch(self.catalog, value)
        self.assertEqual(report['counts'], {'current': 3, 'stale': 0, 'missing': 0})
        self.assertNotEqual(report['originalCatalog']['version'], report['currentCatalog']['version'])

    def test_report_escapes_every_context_without_script_or_external_fetch_elements(self):
        attack = '<img src="https://bad.test/pixel" onerror="alert(1)"><script>alert(2)</script>'
        self.raw['text'] = attack
        self.raw['examples'] = [attack]
        self.entry['notes'][0]['data']['summary'] = attack
        self.credits[0]['licenseText'] = attack
        self.credits[0]['url'] = 'https://example.org/?q=" onmouseover="alert(3)'
        self.publish()
        queue = review.queue(self.catalog, priority=self.priority(attack))
        value = batch.create_batch(self.catalog, queue, batch_id=attack)
        value = batch.record_decision(self.catalog, value, value['items'][0]['itemId'], decision='ambiguous', note=attack)
        html = batch.render_report(self.catalog, value)
        parser = Elements()
        parser.feed(html)
        self.assertTrue(html.startswith('<!doctype html>'))
        self.assertIn('&lt;script&gt;', html)
        self.assertIn('Content-Security-Policy', html)
        self.assertFalse(any(tag in {'script', 'img', 'iframe', 'link', 'form', 'object', 'embed'} for tag, _ in parser.elements))
        self.assertFalse(any(name.startswith('on') for _, attrs in parser.elements for name in attrs))
        self.assertTrue(all(attrs.get('href', '').startswith('https://') for tag, attrs in parser.elements if tag == 'a'))
        self.assertIn('WordNet 例句属于来源义项', html)
        self.assertIn('来源、修改说明与完整许可', html)

    def test_resealed_archived_scope_is_rejected_and_even_invalid_sense_ids_are_escaped(self):
        value = self.make_batch(kind='candidates')
        item = value['items'][0]
        context = value['contexts']['1']
        attack = '<img src="https://bad.test/pixel" onerror="alert(1)">'
        context['entry']['senses'][0]['id'] = attack
        context['entry']['senses'] = context['entry']['senses'][:1]
        source = context['japaneseDefinitions'][0]
        source['candidates'][0]['sense'] = attack
        source['candidates'][0]['targetHash'] = ja.source_hash(context['entry'], context['entry']['senses'][0])
        queue = item['queueItem']
        queue['source'] = deepcopy(source)
        queue['targets'] = [{'sense': attack, 'targetHash': source['candidates'][0]['targetHash'],
                             'sharedGlosses': source['candidates'][0]['sharedGlosses'],
                             'context': ja.source_projection(context['entry'], context['entry']['senses'][0])}]
        item['targetSenses'] = [attack]
        identity = batch._identity(queue)
        item['fingerprints'] = batch._fingerprints(context, identity, [attack])
        batch._seal(value)
        with self.assertRaisesRegex(ValueError, 'sense ID/schema'):
            batch.render_report(self.catalog, value)
        # Defense in depth: rendering helpers escape the value even if a future
        # caller bypasses the public batch API's complete context validation.
        fragment = batch._context_html(context, identity, [attack])
        self.assertNotIn(attack, fragment)
        self.assertIn('&lt;img', fragment)
        parser = Elements()
        parser.feed(fragment)
        self.assertFalse(any(tag in {'img', 'script'} for tag, _ in parser.elements))
        self.assertFalse(any(name.startswith('on') for _, attrs in parser.elements for name in attrs))

    def test_closed_batch_queue_and_priority_schemas_reject_additional_payloads(self):
        queue = review.queue(self.catalog, priority=self.priority())
        value = batch.create_batch(self.catalog, queue, batch_id='closed-schema')
        for location in ('batch', 'item', 'context', 'entry', 'definition', 'queue',
                         'queueItem', 'draft', 'priority', 'selection', 'priorityWord'):
            with self.subTest(location=location):
                changed = deepcopy(value)
                item = changed['items'][0]
                destinations = {'batch': changed, 'item': item, 'context': changed['contexts']['1'],
                                'entry': changed['contexts']['1']['entry'],
                                'definition': changed['contexts']['1']['japaneseDefinitions'][0],
                                'queue': changed['queue'], 'queueItem': item['queueItem'],
                                'draft': item['queueItem']['draft'], 'priority': item['queueItem']['priority'],
                                'selection': changed['queue']['selection'],
                                'priorityWord': item['queueItem']['priority']['words'][0]}
                destinations[location]['privateMemberId'] = 'SYNTHETIC_PRIVATE_MARKER'
                batch._seal(changed)
                with self.assertRaises(ValueError):
                    batch._validate_batch(changed)
        queue['selection']['privateMemberId'] = 'SYNTHETIC_PRIVATE_MARKER'
        with self.assertRaisesRegex(ValueError, 'selection metadata'):
            batch.create_batch(self.catalog, queue, batch_id='private-metadata')

    def test_batch_corruption_private_fields_and_missing_chinese_context_fail_closed(self):
        value = self.make_batch()
        changed = deepcopy(value)
        changed['items'][0]['decision'] = 'drafted'
        with self.assertRaisesRegex(ValueError, 'batch fingerprint changed'):
            batch.recheck_batch(self.catalog, changed)
        (self.root / 'chinese-references.json').unlink()
        with self.assertRaisesRegex(ValueError, 'Chinese review context is missing'):
            batch.recheck_batch(self.catalog, value)
        self.entry['examEvidence'] = [{'word_id': 'PRIVATE_SYNTHETIC_MARKER'}]
        self.publish()
        with self.assertRaisesRegex(ValueError, 'public entries, not private evidence'):
            self.make_batch()

    def test_unreviewed_reference_queue_and_empty_selection_remain_compatible(self):
        self.raw['englishGlosses'] = []
        self.publish()
        value = self.make_batch(kind='unreviewed')
        self.assertEqual(value['items'][0]['queueItem']['source']['status'], 'reference')
        self.assertEqual(value['items'][0]['targetSenses'], [1, 2])
        queue = review.queue(self.catalog, kind='candidates')
        self.assertEqual(queue['selected'], 0)
        empty = batch.create_batch(self.catalog, queue, batch_id='empty')
        self.assertEqual(batch.recheck_batch(self.catalog, empty)['counts'], {'current': 0, 'stale': 0, 'missing': 0})
        self.assertIn('日文释义审校批次', batch.render_report(self.catalog, empty))


if __name__ == '__main__':
    unittest.main()
