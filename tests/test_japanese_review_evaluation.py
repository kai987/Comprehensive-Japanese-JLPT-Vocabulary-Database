import hashlib
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from scripts import japanese_layer as layer
from scripts import japanese_review_evaluation as evaluation


FIXTURE = Path(__file__).parent / 'fixtures/japanese-review-evaluation-v1.json'
FIXTURE_HASH = '8cd9a2a2c7fcea61410538694160482f4aaa20eaffc8996a93fa7af46b59bddc'


class JapaneseReviewEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.fixture = evaluation.load_fixture(FIXTURE)
        self.synthetic = deepcopy(self.fixture)
        self.synthetic['cases'] = [c for c in self.synthetic['cases']
                                   if c['stratum'] == 'synthetic_contract']
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / 'evaluation.json'

    def write(self, value=None, *, reseal=True):
        value = deepcopy(self.synthetic if value is None else value)
        if reseal:
            value['fixtureHash'] = evaluation.fixture_hash(value)
        self.path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
        return self.path

    def one_case(self, name):
        value = deepcopy(self.synthetic)
        value['cases'] = [c for c in value['cases'] if c['id'] == name]
        self.assertEqual(len(value['cases']), 1)
        return value

    def test_fixed_metadata_and_no_real_dictionary_payloads(self):
        self.assertEqual(self.fixture['fixtureHash'], FIXTURE_HASH)
        self.assertEqual(self.fixture['humanGoldCases'], 0)
        synthetic = [c for c in self.fixture['cases'] if c['stratum'] == 'synthetic_contract']
        public = [c for c in self.fixture['cases'] if c['stratum'] == 'ai_assessed_public']
        self.assertEqual(len(synthetic), 29)
        self.assertEqual(len(public), 28)
        self.assertEqual(len({c['entryId'] for c in public}), 26)
        disallowed = {'entry', 'records', 'text', 'glosses', 'forms', 'readings',
                      'pairs', 'examples', 'englishGlosses', 'englishDefinitions'}

        def check(value):
            if isinstance(value, dict):
                self.assertFalse(disallowed & value.keys())
                for child in value.values():
                    check(child)
            elif isinstance(value, list):
                for child in value:
                    check(child)

        for case in public:
            check(case)
            self.assertIs(case['assessment']['humanReviewed'], False)
            self.assertEqual(case['assessment']['method'], 'ai_assisted')
        self.assertGreaterEqual(sum(bool(c['assessment']['ambiguities']) for c in public), 1)

    def test_actual_matcher_contracts_and_conservative_misses(self):
        report = evaluation.evaluate(self.write())
        result = report['strata']['synthetic_contract']
        self.assertEqual(report['engine']['call'], 'scripts.japanese_layer.match_entry')
        self.assertEqual(report['engine']['sourceSha256'],
                         hashlib.sha256(Path(layer.__file__).read_bytes()).hexdigest())
        self.assertIs(report['contractPassed'], True)
        self.assertEqual((result['contractPassed'], result['contractFailed']), (29, 0))
        self.assertEqual((result['truePositive'], result['falsePositive'], result['falseNegative']), (16, 0, 6))
        self.assertEqual(result['referenceOnlyFalseNegatives'], 6)
        self.assertEqual(result['precision'], {'numerator': 16, 'denominator': 16, 'value': 1.0})
        self.assertEqual(result['recall'], {'numerator': 16, 'denominator': 22, 'value': 16 / 22})
        self.assertEqual(result['forcedAssignments'], 0)
        self.assertEqual(report['strata']['ai_assessed_public']['cases'], 0)
        self.assertNotIn('accuracy', report)

    def test_multiple_candidates_remain_unreviewed_and_separate(self):
        report = evaluation.evaluate(self.write(self.one_case('synthetic-independent-sources-and-ambiguity')))
        case = report['cases'][0]
        self.assertEqual([s['candidateSenses'] for s in case['sources']], [[1, 2], [3]])
        self.assertTrue(all(s['reviewStatus'] == 'unreviewed' for s in case['sources']))
        self.assertEqual(case['ambiguity']['preservedGroups'], 1)
        self.assertEqual(case['ambiguity']['forcedWinnerGroups'], 0)

    def test_public_cases_cannot_silently_fall_back_to_synthetic_data(self):
        with self.assertRaisesRegex(ValueError, 'require --catalog and --sources; none were evaluated'):
            evaluation.evaluate(FIXTURE)
        with self.assertRaisesRegex(ValueError, 'require --catalog and --sources'):
            evaluation.evaluate(FIXTURE, catalog=self.directory.name)

    def catalog_headers(self, **changes):
        # This helper tests validation-context selection, not a fake seal or a
        # fake public matcher run. Real catalog checks remain in _public_inputs.
        reference = deepcopy(self.fixture['provenance']['catalogLock'])
        header = {key: reference[key] for key in ('created', 'snapshot', 'version')}
        header.update(changes)
        root = Path(self.directory.name) / 'candidate'
        root.mkdir()
        (root / 'manifest.json').write_text(json.dumps(header), encoding='utf-8')
        (root / 'catalog-integrity.json').write_text(
            json.dumps({'schema': 1, 'producer': 'c' * 64, 'files': {}}), encoding='utf-8')
        return root, reference

    def test_rebuilt_catalog_uses_actual_producer_and_version(self):
        root, reference = self.catalog_headers(version='b' * 20)
        original_reference = deepcopy(reference)
        actual_root, actual, frozen = evaluation._catalog_context(root, reference)
        self.assertEqual(actual_root, root)
        self.assertEqual(actual['producer'], 'c' * 64)
        self.assertEqual(actual['version'], 'b' * 20)
        self.assertEqual(actual['snapshot'], reference['snapshot'])
        self.assertEqual(actual['inventory_sha256'],
                         hashlib.sha256((root / 'catalog-integrity.json').read_bytes()).hexdigest())
        self.assertEqual(frozen, actual)
        self.assertEqual(reference, original_reference)

    def test_other_source_snapshot_retains_normal_freshness(self):
        root, reference = self.catalog_headers(snapshot='d' * 64)
        _, actual, frozen = evaluation._catalog_context(root, reference)
        self.assertEqual(actual['snapshot'], 'd' * 64)
        self.assertIsNone(frozen)

    def test_version_directory_resolves_actual_manifest_not_reference_version(self):
        root, reference = self.catalog_headers(version='b' * 20)
        version_root = root / ('b' * 20)
        version_root.mkdir()
        actual_root, actual, _ = evaluation._catalog_context(version_root, reference)
        self.assertEqual(actual_root, root)
        self.assertEqual(actual['version'], 'b' * 20)
        with self.assertRaisesRegex(ValueError, 'version directory does not match manifest'):
            evaluation._catalog_context(root / reference['version'], reference)

    def test_changed_fixture_is_rejected_without_resealing(self):
        changed = deepcopy(self.fixture)
        changed['assessmentPolicy']['selection'] = 'altered selection'
        with self.assertRaisesRegex(ValueError, 'fixture hash mismatch'):
            evaluation.load_fixture(self.write(changed, reseal=False))

    def test_source_evidence_change_is_rejected_even_with_resealed_fixture(self):
        changed = self.one_case('synthetic-exact-pair')
        changed['cases'][0]['records'][0]['text'] = '変更された合成テキスト。'
        with self.assertRaisesRegex(ValueError, 'source fingerprint mismatch'):
            evaluation.evaluate(self.write(changed))

    def test_rehashed_source_still_must_match_fixed_case_hash(self):
        changed = self.one_case('synthetic-exact-pair')
        record = changed['cases'][0]['records'][0]
        record['examples'].append('別の合成例文。')
        record['sourceHash'] = layer.digest({k: v for k, v in record.items() if k != 'sourceHash'})
        with self.assertRaisesRegex(ValueError, 'evaluation source fingerprint mismatch'):
            evaluation.evaluate(self.write(changed))

    def test_target_context_change_is_rejected(self):
        changed = self.one_case('synthetic-inherited-pos')
        changed['cases'][0]['entry']['senses'][0]['pos'] = ['v1']
        with self.assertRaisesRegex(ValueError, 'target fingerprint mismatch'):
            evaluation.evaluate(self.write(changed))

    def test_incomplete_or_duplicate_labels_are_rejected(self):
        changed = self.one_case('synthetic-exact-pair')
        changed['cases'][0]['assessment']['labels'] = []
        with self.assertRaisesRegex(ValueError, 'cover every source/target edge'):
            evaluation.load_fixture(self.write(changed))
        changed = self.one_case('synthetic-exact-pair')
        labels = changed['cases'][0]['assessment']['labels']
        labels.append(deepcopy(labels[0]))
        with self.assertRaisesRegex(ValueError, 'duplicate evaluation edge label'):
            evaluation.load_fixture(self.write(changed))

    def test_duplicate_case_and_public_payload_are_rejected(self):
        changed = self.one_case('synthetic-exact-pair')
        changed['cases'].append(deepcopy(changed['cases'][0]))
        with self.assertRaisesRegex(ValueError, 'duplicate evaluation case ID'):
            evaluation.load_fixture(self.write(changed))
        changed = deepcopy(self.fixture)
        public = next(c for c in changed['cases'] if c['stratum'] == 'ai_assessed_public')
        public['entry'] = {'id': public['entryId']}
        with self.assertRaisesRegex(ValueError, 'invalid evaluation case fields'):
            evaluation.load_fixture(self.write(changed))

    def test_ambiguity_requires_explicit_positive_assessments(self):
        changed = self.one_case('synthetic-ambiguous-two-senses')
        changed['cases'][0]['assessment']['labels'][1]['label'] = 'unassessed'
        with self.assertRaisesRegex(ValueError, 'invalid evaluation ambiguity group'):
            evaluation.load_fixture(self.write(changed))

    def test_zero_denominators_are_null_and_unknowns_do_not_boost_precision(self):
        report = evaluation.evaluate(self.write(self.one_case('synthetic-wrong-form')))
        metrics = report['strata']['synthetic_contract']
        self.assertEqual(metrics['trueNegative'], 1)
        self.assertIsNone(metrics['precision']['value'])
        self.assertIsNone(metrics['recall']['value'])
        changed = self.one_case('synthetic-exact-pair')
        changed['cases'][0]['assessment']['labels'][0]['label'] = 'unassessed'
        report = evaluation.evaluate(self.write(changed))
        metrics = report['strata']['synthetic_contract']
        self.assertEqual(metrics['candidateEdges'], 1)
        self.assertEqual(metrics['unassessedPredictions'], 1)
        self.assertEqual(metrics['precision'], {'numerator': 0, 'denominator': 0, 'value': None})

    def test_contract_failure_is_reported_without_inventing_a_semantic_success(self):
        changed = self.one_case('synthetic-exact-pair')
        changed['cases'][0]['contract']['rows'] = []
        report = evaluation.evaluate(self.write(changed))
        self.assertEqual(report['status'], 'evaluated')
        self.assertIs(report['contractPassed'], False)
        self.assertEqual(report['strata']['synthetic_contract']['contractFailed'], 1)
        self.assertEqual(report['strata']['synthetic_contract']['truePositive'], 1)

    def test_results_are_deterministic_and_comparison_requires_same_fixture(self):
        path = self.write()
        before = path.read_bytes()
        first, second = evaluation.evaluate(path), evaluation.evaluate(path)
        self.assertEqual(first, second)
        self.assertEqual(path.read_bytes(), before)
        comparison = evaluation.compare_results(first, second)
        self.assertEqual(comparison['changedCases'], [])
        for stratum in evaluation.STRATA:
            self.assertEqual(comparison['deltas'][stratum]['truePositive'], 0)
        changed = deepcopy(second)
        changed['fixtureHash'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'cannot compare different evaluation fixtures'):
            evaluation.compare_results(first, changed)


if __name__ == '__main__':
    unittest.main()
