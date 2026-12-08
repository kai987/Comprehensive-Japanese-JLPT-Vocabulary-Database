"""Resealed tampering must fail independent learning-registry and parent proof."""
import json
import unittest
from copy import deepcopy

from benchmarks import japanese_learning_audit as audit
from tests.test_japanese_learning import LearningFixture, fingerprint, reseal


class JapaneseLearningAuditTests(LearningFixture):
    def setUp(self):
        super().setUp()
        self.publish()

    def verify(self, files=None):
        return audit.audit(self.root, self.manifest, self.inventory() if files is None else files,
                           registry_path=self.registry, editorial_path=self.editorial)

    def replace_both(self, rows):
        self.write(self.registry, rows)
        self.publish(rows)

    def test_independent_proof_identifies_only_new_file_and_aggregates_dependencies(self):
        proof = self.verify()
        relative = self.version + '/japanese-learning.json'
        self.assertEqual(proof['files'], [relative])
        self.assertEqual(proof['file_count'], 1)
        self.assertEqual(proof['dependency_file_count'], 3)
        self.assertEqual(proof['counts'], {'entry': 1, 'note': 2, 'collocation': 2,
                                          'exampleTranslation': 2, 'reviewed': 0})
        self.assertEqual(proof['files_sha256'], fingerprint({relative: self.inventory()[relative]}))
        self.assertNotIn(str(self.work), json.dumps(proof))
        self.assertNotIn('合成案例', json.dumps(proof, ensure_ascii=False))

    def test_resealed_text_translation_and_pair_changes_cannot_replace_committed_registry(self):
        for field in ('explanationZh', 'usageZh', 'distinctionZh', 'collocations', 'exampleTranslations', 'pairs'):
            rows = deepcopy(self.rows)
            if field == 'pairs':
                rows[0][field] = deepcopy(rows[1][field])
            elif isinstance(rows[0][field], list):
                rows[0][field][0]['zh'] += ' 未授权修改'
            else:
                rows[0][field] += ' 未授权修改'
            reseal(rows[0])
            self.publish(rows)  # A fresh inventory is computed by verify().
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'differs from the committed registry'):
                self.verify()

    def test_resealed_missing_one_or_all_records_cannot_hide_omissions(self):
        self.publish(self.rows[:1])
        with self.assertRaisesRegex(ValueError, 'committed registry'):
            self.verify()
        (self.base / 'japanese-learning.json').unlink()
        for key in audit.CAPABILITIES:
            self.manifest.pop(key)
        with self.assertRaisesRegex(ValueError, 'missing from publication'):
            self.verify()

    def test_registry_cannot_authorize_a_pair_from_a_different_sense(self):
        rows = deepcopy(self.rows)
        rows[0]['pairs'] = deepcopy(rows[1]['pairs'])
        reseal(rows[0])
        self.replace_both(rows)
        with self.assertRaisesRegex(ValueError, 'exceed the permitted parent scope'):
            self.verify()

    def test_registry_cannot_translate_an_invented_or_reordered_parent_example(self):
        for sequence in (list(reversed(self.rows[0]['exampleTranslations'])),
                         [{'ja': '登録されていない例。', 'zh': '不存在的原句'}]):
            rows = deepcopy(self.rows)
            rows[0]['exampleTranslations'] = sequence
            reseal(rows[0])
            self.replace_both(rows)
            with self.subTest(sequence=sequence), self.assertRaisesRegex(ValueError, 'complete original sequence'):
                self.verify()

    def test_old_definition_fingerprint_is_independently_checked_against_parent_editorial(self):
        rows = deepcopy(self.rows)
        rows[0]['definitionHash'] = 'f' * 64
        reseal(rows[0])
        self.replace_both(rows)
        with self.assertRaisesRegex(ValueError, 'committed editorial authorization'):
            self.verify()

    def test_changed_parent_text_and_rehashed_source_still_require_committed_editorial(self):
        definitions = deepcopy(self.definitions)
        definitions[0]['text'] += '未登録の変更。'
        source = {key: definitions[0][key] for key in (
            'source', 'sourceEntry', 'sourceSense', 'targetHash', 'text', 'examples', 'method')}
        definitions[0]['sourceHash'] = fingerprint(source)
        self.write(self.base / 'japanese/entries/1.json', [{'id': 1, 'definitions': definitions}])
        rows = deepcopy(self.rows)
        rows[0]['definitionHash'] = definitions[0]['sourceHash']
        reseal(rows[0])
        self.replace_both(rows)
        with self.assertRaisesRegex(ValueError, 'committed editorial authorization'):
            self.verify()

    def test_changed_core_inherited_pos_and_restrictions_are_not_ignored(self):
        for change in ('pos', 'restrictions'):
            entry = deepcopy(self.entry)
            if change == 'pos':
                entry['senses'][0]['pos'].append('vt')
            else:
                entry['senses'][0]['restrictions'] = []
            self.write(self.base / 'entries/1.json', [entry])
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, 'target fingerprint changed'):
                self.verify()

    def test_human_review_or_other_source_attribution_cannot_be_forged(self):
        definitions = deepcopy(self.definitions)
        definitions[0].update(reviewStatus='reviewed', reviewer='Invented human', reviewDate='2026-12-09')
        self.write(self.base / 'japanese/entries/1.json', [{'id': 1, 'definitions': definitions}])
        with self.assertRaisesRegex(ValueError, 'committed editorial authorization'):
            self.verify()
        self.write(self.base / 'japanese/entries/1.json', [{'id': 1, 'definitions': self.definitions}])
        credits = json.loads((self.base / 'japanese/sources.json').read_text())
        next(row for row in credits if row['id'] == 'jmdict_ja_supplement')['attribution'] = 'Attributed to Tomoshi'
        self.write(self.base / 'japanese/sources.json', credits)
        with self.assertRaisesRegex(ValueError, 'attribution or license differs'):
            self.verify()

    def test_missing_extra_symlink_or_unsealed_file_is_rejected(self):
        inventory = self.inventory()
        inventory.pop(self.version + '/japanese-learning.json')
        with self.assertRaisesRegex(ValueError, 'missing or extra'):
            self.verify(inventory)
        extra = self.base / 'japanese-learning-extra.json'
        self.write(extra, [])
        with self.assertRaisesRegex(ValueError, 'missing or extra'):
            self.verify()
        extra.unlink()
        inventory = self.inventory()
        name = self.version + '/japanese-learning.json'
        inventory[name]['bytes'] = float(inventory[name]['bytes'])
        with self.assertRaisesRegex(ValueError, 'sealed inventory'):
            self.verify(inventory)
        path = self.base / 'japanese-learning.json'
        path.unlink()
        path.symlink_to(self.registry)
        with self.assertRaises(ValueError):
            self.verify()

    def test_counts_private_fields_and_independent_parent_registry_are_required(self):
        self.manifest['japaneseLearningEntryCount'] = True
        with self.assertRaisesRegex(ValueError, 'counts differ'):
            self.verify()
        self.manifest['japaneseLearningEntryCount'] = 1
        rows = deepcopy(self.rows)
        rows[0]['privateMemberId'] = 'SYNTHETIC_PRIVATE_MARKER'
        reseal(rows[0])
        self.replace_both(rows)
        with self.assertRaisesRegex(ValueError, 'record fields'):
            self.verify()
        self.replace_both(self.rows)
        self.write(self.editorial, [])
        with self.assertRaisesRegex(ValueError, 'editorial authorization is missing'):
            self.verify()


if __name__ == '__main__':
    unittest.main()
