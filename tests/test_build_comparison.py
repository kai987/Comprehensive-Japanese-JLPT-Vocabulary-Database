"""Additional paging must not hide changes to existing public data."""
import copy
import importlib.util
from pathlib import Path
import sys
import unittest

BENCHMARKS = Path(__file__).resolve().parents[1] / 'benchmarks'
sys.path.insert(0, str(BENCHMARKS))
spec = importlib.util.spec_from_file_location('data_build_comparison', BENCHMARKS / 'data-build-performance.py')
comparison = importlib.util.module_from_spec(spec)
spec.loader.exec_module(comparison)


class BuildComparisonTests(unittest.TestCase):
    def pair(self):
        baseline = {'public_manifest': {'version': 'old', 'entries': 2},
                    'public_files': {'manifest.json': {'bytes': 1, 'sha256': 'manifest-old'},
                                     'old/entries/1.json': {'bytes': 10, 'sha256': 'entry'},
                                     'old/chinese-references.json': {'bytes': 20, 'sha256': 'references'},
                                     'old/chinese-supplements.json': {'bytes': 30, 'sha256': 'supplements'}},
                    'chinese_references': {'count': 1}, 'chinese_candidates': {'count': 1},
                    'chinese_supplements': {'count': 1}}
        candidate = copy.deepcopy(baseline)
        candidate['public_manifest'].update(version='new', browseIndex=1, browseBlockSize=960)
        candidate['public_files'] = {key.replace('old/', 'new/'): value
                                     for key, value in candidate['public_files'].items()}
        candidate['public_files']['manifest.json']['sha256'] = 'manifest-new'
        candidate['public_files']['new/browse/all-N1.json'] = {'bytes': 5, 'sha256': 'proved-page'}
        candidate['paging_verification'] = {'files': ['new/browse/all-N1.json']}
        return baseline, candidate

    def test_paging_only_preserves_existing_data_and_allows_proved_new_files(self):
        old, new = self.pair()
        left, right, scope = comparison.comparison_pair(old, new)
        self.assertEqual(left, right)
        self.assertIn('paging files independently proved', scope)

    def test_paging_only_cannot_hide_modified_old_chinese_bytes_or_counts(self):
        for filename in ('chinese-references.json', 'chinese-supplements.json'):
            with self.subTest(file=filename):
                old, new = self.pair()
                new['public_files']['new/' + filename]['sha256'] = 'changed'
                with self.assertRaisesRegex(ValueError, 'Chinese public bytes changed'):
                    comparison.comparison_pair(old, new)
        old, new = self.pair()
        new['chinese_candidates']['count'] += 1
        with self.assertRaisesRegex(ValueError, 'existing Chinese change'):
            comparison.comparison_pair(old, new)

    def test_existing_entry_changes_and_unproved_extra_files_still_differ(self):
        for path in ('new/entries/1.json', 'new/browse/unproved.json'):
            with self.subTest(file=path):
                old, new = self.pair()
                new['public_files'][path] = {'bytes': 12, 'sha256': 'unregistered'}
                left, right, _ = comparison.comparison_pair(old, new)
                self.assertNotEqual(left, right)


if __name__ == '__main__':
    unittest.main()
