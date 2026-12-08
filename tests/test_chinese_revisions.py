from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from scripts import chinese_revisions as cr


class RevisionTests(unittest.TestCase):
    def setUp(self):
        self.entry = {
            'id': 1000000, 'forms': ['試験語'], 'readings': ['しけんご'],
            'senses': [{'id': 1, 'glosses': [
                {'lang': 'eng', 'text': 'to be paid (e.g. taxes)', 'kind': None}],
                'pos': ['v5r', 'vi'], 'restrictions': [], 'notes': ['usage note']}],
            'translations': [{'master_sense': 1, 'source_id': '1000000',
                              'source_sense': 0, 'review_status': 'source_unreviewed',
                              'glosses': [{'text': '原中文'}]}]
        }
        self.row = {
            'id': self.entry['id'],
            'source': deepcopy(cr.source_of(self.entry, self.entry['senses'][0],
                                           self.entry['translations'][0])),
            'glosses': ['修订后的中文'], 'reason': 'Correct the frozen source translation.',
            'evidence': ['https://www.edrdg.org/'],
            'method': 'ai_assisted', 'reviewStatus': 'unreviewed'
        }

    def load(self, rows):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'input.json'
            path.write_text(json.dumps(rows, ensure_ascii=False), encoding='utf-8')
            return cr.load(path)

    def build(self, entry=None, row=None):
        row = self.row if row is None else row
        key = (row['id'], row['source']['sense']['id'], row['source']['translation']['source_sense'])
        builder = cr.Revisions({key: row})
        builder.match(self.entry if entry is None else entry)
        return builder, builder.finish()

    def test_exact_source_binding_and_original_entry_unchanged(self):
        original_entry, original_row = deepcopy(self.entry), deepcopy(self.row)
        records = self.load([self.row])
        self.assertEqual(list(records), [(1000000, 1, 0)])
        builder = cr.Revisions(records)
        builder.match(self.entry)
        rows = builder.finish()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row['id'], row['sense'], row['sourceId'], row['sourceSense']),
                         (1000000, 1, '1000000', 0))
        self.assertEqual(row['originalGlosses'], ['原中文'])
        self.assertEqual(row['glosses'], ['修订后的中文'])
        self.assertEqual(row['source'], 'Tomoshi')
        self.assertEqual((row['method'], row['reviewStatus']), ('ai_assisted', 'unreviewed'))
        cr.validate_entry(self.entry, cr.validate(rows)[1000000])
        self.assertEqual(self.entry, original_entry)
        self.assertEqual(self.row, original_row)
        self.assertEqual(self.entry['translations'][0]['review_status'], 'source_unreviewed')
        rows[0]['glosses'].append('mutated return value')
        self.assertEqual(builder.finish()[0]['glosses'], ['修订后的中文'])
        self.assertEqual(self.entry, original_entry)

    def test_changed_english_pos_restrictions_and_notes_never_apply(self):
        for field, value in [
            ('glosses', [{'lang': 'eng', 'text': 'different meaning', 'kind': None}]),
            ('pos', ['v5r', 'vt']),
            ('restrictions', [{'type': 'stagr', 'value': 'しけんご'}]),
            ('notes', ['changed usage note']),
        ]:
            with self.subTest(field=field):
                changed = deepcopy(self.entry)
                changed['senses'][0][field] = value
                builder, rows = self.build(changed)
                self.assertEqual(rows, [])
                self.assertEqual(builder.skipped['source_changed'], 1)

    def test_changed_identity_never_applies(self):
        for field, value in [('forms', ['別表記']), ('readings', ['べつよみ']), ('id', 1000001)]:
            with self.subTest(field=field):
                changed = deepcopy(self.entry)
                changed[field] = value
                self.assertEqual(self.build(changed)[1], [])

    def test_changed_old_chinese_source_id_source_sense_and_review_status_skip(self):
        for field, value in [
            ('glosses', [{'text': '旧中文已变化'}]),
            ('source_id', '1000001'), ('source_sense', 1),
            ('master_sense', 2), ('review_status', 'reviewed'),
        ]:
            with self.subTest(field=field):
                changed = deepcopy(self.entry)
                changed['translations'][0][field] = value
                self.assertEqual(self.build(changed)[1], [])

    def test_missing_or_duplicate_original_record_never_applies(self):
        cases = []
        changed = deepcopy(self.entry); changed['translations'] = []; cases.append(changed)
        changed = deepcopy(self.entry); changed['senses'] = []; cases.append(changed)
        changed = deepcopy(self.entry); changed['senses'] *= 2; cases.append(changed)
        changed = deepcopy(self.entry); changed['translations'] *= 2; cases.append(changed)
        changed = deepcopy(self.entry); changed['translations'][0]['glosses'] = []; cases.append(changed)
        changed = deepcopy(self.entry); changed['translations'][0]['glosses'] = [{'text': ' '}]; cases.append(changed)
        for changed in cases:
            with self.subTest(entry=changed):
                self.assertEqual(self.build(changed)[1], [])

    def test_validate_entry_rejects_stale_original_and_tampered_fingerprint(self):
        rows = self.build()[1]
        changes = []
        changed = deepcopy(self.entry); changed['senses'][0]['glosses'][0]['text'] = 'changed'; changes.append(changed)
        changed = deepcopy(self.entry); changed['translations'][0]['glosses'][0]['text'] = '变更'; changes.append(changed)
        changed = deepcopy(self.entry); changed['forms'] = ['別']; changes.append(changed)
        changed = deepcopy(self.entry); changed['translations'][0]['review_status'] = 'reviewed'; changes.append(changed)
        changed = deepcopy(self.entry); changed['translations'] *= 2; changes.append(changed)
        for changed in changes:
            with self.subTest(entry=changed), self.assertRaisesRegex(ValueError, 'revision target'):
                cr.validate_entry(changed, cr.validate(rows)[1000000])
        for field, value in [('sourceHash', '0' * 64), ('originalGlosses', ['伪造原文'])]:
            with self.subTest(field=field):
                changed_rows = deepcopy(rows)
                changed_rows[0][field] = value
                with self.assertRaisesRegex(ValueError, 'revision target'):
                    cr.validate_entry(self.entry, cr.validate(changed_rows)[1000000])

    def test_validate_entry_rejects_group_key_or_entry_identity_mismatch(self):
        row = self.build()[1][0]
        for key in [(2, 0), (1, 1), (True, 0), '1:0']:
            with self.subTest(key=key), self.assertRaises(ValueError):
                cr.validate_entry(self.entry, {key: row})
        changed = deepcopy(self.entry); changed['id'] += 1
        with self.assertRaises(ValueError):
            cr.validate_entry(changed, {(1, 0): row})

    def test_strict_input_keys_types_and_nonempty_original(self):
        cases = []
        for field, value in [('id', True), ('glosses', []), ('glosses', [' ']),
                             ('glosses', ['译文', '译文']), ('reason', ''),
                             ('evidence', []), ('evidence', ['not-a-url']),
                             ('evidence', ['javascript:alert(1)']),
                             ('evidence', ['https://user:password@example.org/']),
                             ('method', 'human'), ('reviewStatus', 'reviewed')]:
            row = deepcopy(self.row); row[field] = value; cases.append(row)
        row = deepcopy(self.row); row['extra'] = 1; cases.append(row)
        row = deepcopy(self.row); del row['reason']; cases.append(row)
        for field, value in [('source_id', 1000000), ('source_id', '1000001'),
                             ('source_sense', -1), ('source_sense', True),
                             ('master_sense', 2), ('master_sense', True),
                             ('glosses', []), ('glosses', [{'text': ''}]),
                             ('glosses', [{'text': '原文', 'extra': 'field'}])]:
            row = deepcopy(self.row); row['source']['translation'][field] = value; cases.append(row)
        for field, value in [('id', True), ('pos', [2]), ('notes', [None]),
                             ('restrictions', [{'type': 'stagr'}]),
                             ('glosses', [{'lang': 'eng', 'text': 3, 'kind': None}])]:
            row = deepcopy(self.row); row['source']['sense'][field] = value; cases.append(row)
        for row in cases:
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.load([row])

    def test_duplicate_input_records_and_json_fields_rejected(self):
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            self.load([self.row, self.row])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'input.json'
            path.write_text('[{"id":1000000,"id":1000001}]', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'duplicate'):
                cr.load(path)

    def test_sidecar_strict_types_duplicates_and_order(self):
        rows = self.build()[1]
        for field, value in [('sourceId', '1000001'), ('sourceSense', True),
                             ('id', True), ('sense', 0), ('sourceHash', 'A' * 64),
                             ('source', 'JMdict'), ('originalGlosses', []),
                             ('glosses', ['']), ('method', 'human'),
                             ('reviewStatus', 'reviewed'), ('evidence', [])]:
            with self.subTest(field=field):
                invalid = deepcopy(rows); invalid[0][field] = value
                with self.assertRaises(ValueError):
                    cr.validate(invalid)
        invalid = deepcopy(rows); invalid[0]['extra'] = 1
        with self.assertRaises(ValueError):
            cr.validate(invalid)
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            cr.validate(rows * 2)
        second = deepcopy(rows[0]); second['id'] += 1; second['sourceId'] = str(second['id'])
        with self.assertRaisesRegex(ValueError, 'unsorted'):
            cr.validate([second, rows[0]])

    def test_finish_sorting_missing_entry_count_and_repeated_match_guard(self):
        other = deepcopy(self.row)
        other['id'] += 1
        other['source']['translation']['source_id'] = str(other['id'])
        records = self.load([other, self.row])
        builder = cr.Revisions(records)
        builder.match(self.entry)
        self.assertEqual(builder.finish()[0]['id'], self.entry['id'])
        self.assertEqual(builder.skipped['entry_missing'], 1)
        other_entry = deepcopy(self.entry)
        other_entry['id'] = other['id']
        other_entry['translations'][0]['source_id'] = str(other['id'])
        builder.match(other_entry)
        rows = builder.finish()
        self.assertEqual([r['id'] for r in rows], [1000000, 1000001])
        self.assertEqual(builder.skipped['entry_missing'], 0)
        self.assertEqual(set(cr.validate(rows)), {1000000, 1000001})
        with self.assertRaisesRegex(ValueError, 'duplicate catalog entry'):
            builder.match(self.entry)

    def test_record_mapping_key_must_match_exact_identity(self):
        for key in [(1000000, 1, 1), (1000000, True, 0), (1000000, 1), '1000000:1:0']:
            with self.subTest(key=key), self.assertRaises(ValueError):
                cr.Revisions({key: self.row})


if __name__ == '__main__':
    unittest.main()
