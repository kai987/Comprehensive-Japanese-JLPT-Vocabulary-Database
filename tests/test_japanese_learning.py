"""Synthetic learning-sidecar contracts; these are not human semantic labels."""
import hashlib
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from scripts import japanese_layer as japanese, japanese_learning as learning


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def reseal(row):
    row['contentHash'] = fingerprint({key: value for key, value in row.items() if key != 'contentHash'})
    return row


def target_hash(entry, number):
    inherited = []
    for sense in entry['senses']:
        if sense['pos']:
            inherited = sense['pos']
        if sense['id'] == number:
            return fingerprint({'id': entry['id'], 'forms': entry['forms'], 'readings': entry['readings'],
                'pairs': sorted(entry['pairs'], key=lambda pair: (pair['form'], pair['reading'])),
                'sense': {'id': number, 'pos': inherited, 'restrictions': sense['restrictions'],
                          'notes': sense['notes'], 'glosses': [dict(gloss, kind=gloss.get('kind'))
                                                             for gloss in sense['glosses']]}})
    raise AssertionError('synthetic sense missing')


def learning_row(entry, edit, definition, *, scoped_pairs=None):
    return reseal({'id': entry['id'], 'sense': edit['sense'], 'definitionKey': definition['key'],
        'definitionHash': definition['sourceHash'], 'targetHash': edit['targetHash'],
        'pairs': deepcopy(scoped_pairs if scoped_pairs is not None else definition['pairs']),
        'explanationZh': '合成案例中的中文学习说明。', 'usageZh': '合成案例中的用法说明。',
        'collocations': [{'ja': '合成の組み合わせ', 'zh': '合成搭配'}],
        'distinctionZh': '这是工具契约案例，不是人工审校的语义基准。',
        'exampleTranslations': [{'ja': example, 'zh': '合成例句的中文对照。'} for example in edit['examples']],
        'method': 'ai_assisted', 'reviewStatus': 'unreviewed'})


class LearningFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.root = self.work / 'public'
        self.version = 'a' * 20
        self.base = self.root / self.version
        self.registry = self.work / 'learning-registry.json'
        self.editorial = self.work / 'japanese-registry.json'
        self.entry = {'id': 1, 'forms': ['空ける', '開ける'], 'readings': ['あける'],
                      'pairs': [{'form': '空ける', 'reading': 'あける'}, {'form': '開ける', 'reading': 'あける'}],
                      'senses': [
                          {'id': 1, 'glosses': [{'lang': 'eng', 'text': 'open', 'kind': None}], 'pos': ['v1'],
                           'restrictions': [{'type': 'stagk', 'value': '開ける'}], 'notes': []},
                          {'id': 2, 'glosses': [{'lang': 'eng', 'text': 'empty', 'kind': None}], 'pos': [],
                           'restrictions': [{'type': 'stagk', 'value': '空ける'}], 'notes': []}]}
        self.edits, self.definitions, self.rows = [], [], []
        for number, form, examples in ((1, '開ける', ['ドアを開ける。', '窓を開ける。']), (2, '空ける', [])):
            edit = {'id': 1, 'sense': number, 'targetHash': target_hash(self.entry, number),
                    'text': '合成テスト用の説明。' + str(number), 'examples': examples,
                    'method': 'ai_assisted', 'reviewStatus': 'unreviewed'}
            source = {'source': 'jmdict_ja_supplement', 'sourceEntry': '1', 'sourceSense': str(number),
                      'targetHash': edit['targetHash'], 'text': edit['text'], 'examples': examples, 'method': 'ai_assisted'}
            definition = {**source, 'key': 'jmdict_ja_supplement:1:' + str(number),
                          'sourceHash': fingerprint(source), 'status': 'supplement', 'sense': number,
                          'reviewStatus': 'unreviewed', 'pairs': [{'form': form, 'reading': 'あける'}]}
            self.edits.append(edit)
            self.definitions.append(definition)
            self.rows.append(learning_row(self.entry, edit, definition))
        self.manifest = {'mode': 'public', 'version': self.version, 'snapshot': 'f' * 64, 'entries': 1,
                         'japaneseIndex': 1, 'japaneseBucketCount': 256, 'japaneseEntryCount': 1,
                         'japaneseDefinitionCount': 2, 'japaneseSupplementCount': 2,
                         'japaneseCandidateCount': 0, 'japaneseReviewedCount': 0}
        self.write(self.registry, self.rows)
        self.write(self.editorial, self.edits)
        self.write(self.base / 'entries/1.json', [self.entry])
        self.write(self.base / 'japanese/sources.json', [dict(japanese.SUPPLEMENT_CREDIT, id=key, name=key)
            if key != 'jmdict_ja_supplement' else dict(japanese.SUPPLEMENT_CREDIT)
            for key in sorted(japanese.CREDIT_IDS)])
        index = []
        for bucket in range(256):
            definitions = [{'id': 1, 'definitions': self.definitions}] if bucket == 1 else []
            self.write(self.base / 'japanese/entries' / f'{bucket}.json', definitions)
            index.append([bucket, int(bucket == 1), 2 if bucket == 1 else 0])
        self.write(self.base / 'japanese/index.json', index)

    def write(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    def publish(self, rows=None):
        rows = self.rows if rows is None else rows
        self.write(self.base / learning.FILENAME, rows)
        self.manifest.update(japaneseLearning=1, japaneseLearningEntryCount=len({row['id'] for row in rows}),
                             japaneseLearningNoteCount=len(rows))

    def inventory(self):
        return {path.relative_to(self.root).as_posix(): {'bytes': path.stat().st_size,
                'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
                for path in self.base.rglob('*.json') if not path.is_symlink()}


class JapaneseLearningTests(LearningFixture):
    def test_writer_preserves_all_parent_bytes_and_pinned_input(self):
        before = {path: path.read_bytes() for path in self.base.rglob('*.json')}
        original = self.registry.read_bytes()
        capability = learning.write_layer(self.base, registry_path=self.registry)
        self.assertEqual(capability, {'japaneseLearning': 1, 'japaneseLearningEntryCount': 1, 'japaneseLearningNoteCount': 2})
        self.assertEqual(json.loads((self.base / learning.FILENAME).read_text()), self.rows)
        self.assertEqual(self.registry.read_bytes(), original)
        self.assertTrue(all(path.read_bytes() == value for path, value in before.items()))
        self.assertEqual(learning.validate_layer(self.base, {**self.manifest, **capability}),
                         {'entry': 1, 'note': 2, 'collocation': 2, 'exampleTranslation': 2, 'reviewed': 0})
        with self.assertRaisesRegex(ValueError, 'already exists'):
            learning.write_layer(self.base, registry_path=self.registry)

    def test_absent_or_empty_registry_does_not_enable_a_layer(self):
        self.assertEqual(learning.write_layer(self.base, registry_path=self.work / 'absent.json'), {})
        self.write(self.registry, [])
        self.assertEqual(learning.write_layer(self.base, registry_path=self.registry), {})
        self.assertFalse((self.base / learning.FILENAME).exists())
        self.registry.unlink()
        self.registry.symlink_to(self.editorial)
        with self.assertRaisesRegex(ValueError, 'input file'):
            learning.load(self.registry)

    def test_closed_fields_identity_scope_and_unreviewed_status_are_required(self):
        changes = [dict(self.rows[0], privateMemberId='SYNTHETIC'), dict(self.rows[0], id=True),
                   dict(self.rows[0], sense=1.0), dict(self.rows[0], definitionKey='wordnet:a:b'),
                   dict(self.rows[0], reviewStatus='reviewed'), dict(self.rows[0], reviewer='Invented'),
                   dict(self.rows[0], method='human'), dict(self.rows[0], usageZh=''),
                   dict(self.rows[0], collocations=[]), dict(self.rows[0], pairs=[]),
                   dict(self.rows[0], pairs=self.rows[0]['pairs'] * 2),
                   dict(self.rows[0], exampleTranslations=[{'ja': 'a', 'zh': 'b', 'source': 'invented'}])]
        for row in changes:
            with self.subTest(fields=row), self.assertRaises(ValueError):
                learning.validate_records([reseal(row)])
        for rows in (list(reversed(self.rows)), [self.rows[0], self.rows[0]]):
            with self.assertRaisesRegex(ValueError, 'duplicate or unordered'):
                learning.validate_records(rows)

    def test_content_fingerprint_covers_all_learning_text_and_binding_fields(self):
        for field in ('explanationZh', 'usageZh', 'distinctionZh', 'definitionHash', 'targetHash'):
            row = deepcopy(self.rows[0])
            row[field] = 'b' * 64 if field.endswith('Hash') else row[field] + ' changed'
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'content fingerprint'):
                learning.validate_records([row])
        for field in ('collocations', 'exampleTranslations'):
            row = deepcopy(self.rows[0])
            row[field][0]['zh'] += ' changed'
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'content fingerprint'):
                learning.validate_records([row])

    def test_old_definition_and_target_pins_are_never_automatically_refreshed(self):
        for field in ('definitionHash', 'targetHash'):
            rows = deepcopy(self.rows)
            rows[0][field] = '0' * 64
            reseal(rows[0])
            self.write(self.registry, rows)
            original = self.registry.read_bytes()
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'fingerprint changed'):
                learning.write_layer(self.base, registry_path=self.registry)
            self.assertEqual(self.registry.read_bytes(), original)
            self.assertFalse((self.base / learning.FILENAME).exists())

    def test_another_actual_pair_is_still_outside_the_target_scope(self):
        rows = deepcopy(self.rows)
        rows[0]['pairs'] = deepcopy(self.rows[1]['pairs'])
        reseal(rows[0])
        with self.assertRaisesRegex(ValueError, 'exceed the actual definition or target scope'):
            learning.validate_bindings(self.base, rows)

    def test_full_original_example_sequence_is_required_including_empty_parent(self):
        sequences = [[], list(reversed(self.rows[0]['exampleTranslations'])),
                     [{'ja': '似ているが元の例文ではない。', 'zh': '错误对照'}]]
        for examples in sequences:
            rows = deepcopy(self.rows)
            rows[0]['exampleTranslations'] = examples
            reseal(rows[0])
            with self.subTest(examples=examples), self.assertRaisesRegex(ValueError, 'every parent example'):
                learning.validate_bindings(self.base, rows)
        rows = deepcopy(self.rows)
        rows[1]['exampleTranslations'] = [{'ja': '新しい例。', 'zh': '新增例句'}]
        reseal(rows[1])
        with self.assertRaisesRegex(ValueError, 'every parent example'):
            learning.validate_bindings(self.base, rows)
        self.assertEqual(learning.validate_bindings(self.base, self.rows)['exampleTranslation'], 2)

    def test_human_review_of_parent_does_not_implicitly_review_or_rebind_learning(self):
        definitions = deepcopy(self.definitions)
        definitions[0].update(reviewStatus='reviewed', reviewer='Synthetic reviewer', reviewDate='2026-12-09')
        self.write(self.base / 'japanese/entries/1.json', [{'id': 1, 'definitions': definitions}])
        with self.assertRaisesRegex(ValueError, 'unreviewed AI-assisted project supplement'):
            learning.validate_bindings(self.base, self.rows)

    def test_changed_inherited_pos_or_missing_parent_cannot_keep_old_learning(self):
        self.entry['senses'][0]['pos'] = ['v1', 'vt']
        self.write(self.base / 'entries/1.json', [self.entry])
        with self.assertRaisesRegex(ValueError, 'target fingerprint'):
            learning.validate_bindings(self.base, self.rows)
        self.write(self.base / 'japanese/entries/1.json', [])
        with self.assertRaisesRegex(ValueError, 'missing'):
            learning.validate_bindings(self.base, self.rows)

    def test_capability_requires_complete_fields_parent_layer_and_exact_counts(self):
        self.assertFalse(learning.validate_capability(self.manifest))
        base = {**self.manifest, 'japaneseLearning': 1, 'japaneseLearningEntryCount': 1, 'japaneseLearningNoteCount': 2}
        for changes in ({'japaneseLearning': True}, {'japaneseIndex': 0}, {'japaneseLearningNoteCount': 2.0},
                        {'japaneseLearningEntryCount': 2}, {'japaneseLearningNoteCount': 3}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                learning.validate_capability({**base, **changes})
        for field in learning.MANIFEST_FIELDS:
            incomplete = dict(base)
            incomplete.pop(field)
            with self.assertRaises(ValueError):
                learning.validate_capability(incomplete)
        self.publish()
        with self.assertRaisesRegex(ValueError, 'undeclared'):
            learning.validate_layer(self.base, {key: value for key, value in self.manifest.items()
                                               if key not in learning.MANIFEST_FIELDS})


class JapaneseLearningRegistryTests(unittest.TestCase):
    def test_project_learning_senses_have_complete_bilingual_examples(self):
        # This is an editorial coverage requirement for the committed project
        # content, not a schema restriction on sources with no examples.
        edits = japanese.load_editorial()
        notes = learning.load()
        by_target = {(row['id'], row['sense']): row for row in notes}
        self.assertGreaterEqual(len(edits), 54)
        self.assertEqual(set(by_target), {(row['id'], row['sense']) for row in edits})
        for edit in edits:
            target = (edit['id'], edit['sense'])
            with self.subTest(target=target):
                note = by_target[target]
                self.assertTrue(edit['examples'])
                self.assertEqual([example['ja'] for example in note['exampleTranslations']],
                                 edit['examples'])
                self.assertTrue(all(example['zh'].strip() for example in note['exampleTranslations']))
                self.assertEqual(note['targetHash'], edit['targetHash'])
                source = {'source': 'jmdict_ja_supplement', 'sourceEntry': str(edit['id']),
                          'sourceSense': str(edit['sense']), 'targetHash': edit['targetHash'],
                          'text': edit['text'], 'examples': edit['examples'], 'method': edit['method']}
                self.assertEqual(note['definitionHash'], fingerprint(source))


if __name__ == '__main__':
    unittest.main()
