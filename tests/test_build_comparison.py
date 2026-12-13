"""Additional paging must not hide changes to existing public data."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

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

    def test_expression_extension_requires_exact_release_bytes_and_counts(self):
        old, new = self.pair()
        old['public_manifest']['snapshot'] = comparison.SOURCE_SHA
        new['public_manifest'].update(snapshot=comparison.SOURCE_SHA, expressionExamples=1,
                                      expressionExampleCount=12019)
        grouped = [[] for _ in range(32)]
        from scripts.expression_examples import registry
        for eid, examples in sorted(registry().items(), key=lambda x: (x[0] % 1024, x[0])):
            grouped[eid % 32].extend(examples)
        for i, rows in enumerate(grouped):
            raw = json.dumps(rows, ensure_ascii=False, separators=(',', ':'), sort_keys=True).encode()
            new['public_files'][f'new/expression-examples/{i}.json'] = {
                'bytes':len(raw), 'sha256':hashlib.sha256(raw).hexdigest()}
        new['public_files_normalized'] = copy.deepcopy(new['public_files'])
        left, right, _ = comparison.comparison_pair(old, new)
        self.assertEqual(left, right)
        for layer in ['public_files','public_files_normalized']:
            for change in ['missing','altered','extra','count']:
                bad = copy.deepcopy(new)
                name = 'new/expression-examples/0.json'
                if change == 'missing':
                    del bad[layer][name]
                elif change == 'altered':
                    bad[layer][name]['sha256'] = '0' * 64
                elif change == 'extra':
                    bad[layer]['new/expression-examples/32.json'] = bad[layer][name]
                else:
                    bad['public_manifest']['expressionExampleCount'] = 12018
                with self.assertRaisesRegex(ValueError, 'expression example'):
                    comparison.comparison_pair(old, bad)
        new['public_files_normalized']['new/entries/1.json']['bytes'] += 1
        left, right, _ = comparison.comparison_pair(old, new)
        self.assertNotEqual(left, right)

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

    def search_pair(self, revisions=False):
        old, new = self.pair()
        new['public_manifest'].update(chineseSearch=1,chineseSearchTermBuckets=128,
                                      chineseSearchEntryBuckets=256)
        names = ([f'new/zh-search/terms/{i}.json' for i in range(128)] +
                 [f'new/zh-search/entries/{i}.json' for i in range(256)] +
                 ['new/pos-ids/noun.json', 'new/learning/0.json'])
        if revisions:
            new['public_manifest']['chineseSearchRevisions'] = 1
            names.append('new/zh-search/revisions.json')
        for name in names:
            new['public_files'][name] = {'bytes': 2, 'sha256': hashlib.sha256(b'[]').hexdigest()}
        files = sorted(names + new['paging_verification']['files'])
        bound = {name: new['public_files'][name] for name in files}
        new['paging_verification'].update(files=files, file_count=len(files),
            bytes=sum(value['bytes'] for value in bound.values()),
            files_sha256=comparison.evidence_digest(bound))
        # The real comparator has both actual and normalized inventories.
        new['public_files_normalized'] = copy.deepcopy(new['public_files'])
        return old, new

    def test_search_proof_is_checked_before_exclusion_and_version_stripping(self):
        old, new = self.search_pair()
        original = copy.deepcopy(new)
        left, right, scope = comparison.comparison_pair(old, new)
        self.assertEqual(left, right)
        self.assertEqual(new, original)
        self.assertIn('384 Chinese search shards', scope)

    def test_revision_extension_needs_both_capability_and_proof(self):
        old, new = self.search_pair(revisions=True)
        left, right, _ = comparison.comparison_pair(old, new)
        self.assertEqual(left, right)
        del new['public_manifest']['chineseSearchRevisions']
        with self.assertRaisesRegex(ValueError, 'proof is incomplete'):
            comparison.comparison_pair(old, new)
        old, new = self.search_pair()
        new['public_manifest']['chineseSearchRevisions'] = 1
        with self.assertRaisesRegex(ValueError, 'proof is incomplete'):
            comparison.comparison_pair(old, new)

    def test_search_proof_cannot_mask_incomplete_stale_or_unrelated_files(self):
        for case in ('missing proof','missing shard','wrong digest','wrong bytes',
                     'duplicate','extra shard','wrong capability','normalized change','core file'):
            with self.subTest(case=case):
                old, new = self.search_pair()
                p = new['paging_verification']
                name = 'new/zh-search/terms/0.json'
                if case == 'missing proof':
                    new.pop('paging_verification')
                elif case == 'missing shard':
                    new['public_files'].pop(name)
                    new['public_files_normalized'].pop(name)
                elif case == 'wrong digest':
                    p['files_sha256'] = '0'*64
                elif case == 'wrong bytes':
                    p['bytes'] += 1
                elif case == 'duplicate':
                    p['files'].append(name)
                elif case == 'extra shard':
                    new['public_files']['new/zh-search/terms/128.json'] = {'bytes':2,'sha256':'extra'}
                elif case == 'wrong capability':
                    new['public_manifest']['chineseSearchTermBuckets'] = True
                elif case == 'normalized change':
                    new['public_files_normalized'][name]['sha256'] = 'altered'
                elif case == 'core file':
                    p['files'].append('new/entries/1.json')
                    p['files'].sort()
                    p['file_count'] = len(p['files'])
                    bound = {key:new['public_files'][key] for key in p['files']}
                    p['bytes'] = sum(value['bytes'] for value in bound.values())
                    p['files_sha256'] = comparison.evidence_digest(bound)
                with self.assertRaisesRegex(ValueError, 'Chinese search comparison proof'):
                    comparison.comparison_pair(old, new)

    def test_combined_search_proofs_and_english_integrity(self):
        old,new=self.search_pair()
        new['public_manifest'].update(englishSearch=1,englishTermBuckets=251,englishPairBuckets=193)
        files=new['public_files']
        extra=['new/en-search/rank.json']+[f'new/en-search/{part}/{n}.json'
                for part,size in [('pairs',193),('terms',251)] for n in range(size)]
        for path in extra:
            files[path]={'bytes':2,'sha256':hashlib.sha256(b'[]').hexdigest()}
        proof=new['paging_verification']
        names=sorted(proof['files']+extra)
        bound={name:files[name] for name in names}
        proof.update(files=names,file_count=len(names),bytes=sum(v['bytes'] for v in bound.values()),
                     files_sha256=comparison.evidence_digest(bound))
        new['public_files_normalized']=copy.deepcopy(files)
        left,right,scope=comparison.comparison_pair(old,new)
        self.assertEqual(left,right)
        self.assertIn('445 English',scope)
        new['public_manifest']['englishPairBuckets']=192
        with self.assertRaisesRegex(ValueError,'English search comparison proof'):
            comparison.comparison_pair(old,new)
        new['public_manifest']['englishPairBuckets']=193
        new['public_files_normalized'][extra[0]]['bytes']=3
        with self.assertRaisesRegex(ValueError,'comparison proof'):
            comparison.comparison_pair(old,new)

    def test_proved_search_does_not_hide_existing_core_changes(self):
        old, new = self.search_pair()
        new['public_files']['new/entries/1.json']['sha256'] = 'changed'
        new['public_files_normalized']['new/entries/1.json']['sha256'] = 'changed'
        left, right, _ = comparison.comparison_pair(old, new)
        self.assertNotEqual(left, right)

    def test_existing_entry_changes_and_unproved_extra_files_still_differ(self):
        for path in ('new/entries/1.json', 'new/browse/unproved.json'):
            with self.subTest(file=path):
                old, new = self.pair()
                new['public_files'][path] = {'bytes': 12, 'sha256': 'unregistered'}
                left, right, _ = comparison.comparison_pair(old, new)
                self.assertNotEqual(left, right)


class BuildFingerprintTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.execute('CREATE TABLE mixed (id INTEGER PRIMARY KEY, nullable, integer_value INTEGER, real_value REAL, text_value TEXT)')
        self.db.execute('CREATE TABLE empty_table (value TEXT)')
        self.db.executemany('INSERT INTO mixed VALUES (?,?,?,?,?)', [
            (3, None, 2**63 - 1, 1.25, '日本語・中文😀'),
            (1, 'present', -(2**63), -1e-200, 'quote" slash\\ newline\n tab\t NUL\x00'),
            (2, None, 0, 1e200, 'e\u0301 / \u2028 \u2029'),
        ])

    def legacy_fingerprint(self):
        schema = [list(row) for row in self.db.execute(
            'SELECT type,name,tbl_name,sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type,name')]
        tables = {}
        for (name,) in self.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
            rows = list(self.db.execute('SELECT * FROM "' + name + '" ORDER BY rowid'))
            raw = b''.join(json.dumps(list(row), ensure_ascii=False, separators=(',', ':')).encode('utf-8') + b'\n'
                           for row in rows)
            tables[name] = {'rows': len(rows), 'sha256': hashlib.sha256(raw).hexdigest()}
        return {'schema_sha256': hashlib.sha256(json.dumps(schema, ensure_ascii=False, separators=(',', ':')).encode('utf-8')).hexdigest(),
                'tables': tables}

    def test_encoder_reuse_preserves_full_mixed_sqlite_fingerprint(self):
        expected = self.legacy_fingerprint()
        self.assertEqual(comparison.validate_db(self.db), expected)
        self.db.row_factory = sqlite3.Row
        self.assertEqual(comparison.validate_db(self.db), expected)
        self.db.row_factory = None
        before = comparison.fingerprint(self.db)
        self.db.execute('UPDATE mixed SET text_value=? WHERE id=3', ('日本語・中文😃',))
        changed = comparison.fingerprint(self.db)
        self.assertEqual(changed['schema_sha256'], before['schema_sha256'])
        self.assertEqual(changed['tables']['mixed']['rows'], before['tables']['mixed']['rows'])
        self.assertNotEqual(changed['tables']['mixed']['sha256'], before['tables']['mixed']['sha256'])
        self.assertEqual(changed, self.legacy_fingerprint())
        self.db.execute('CREATE INDEX mixed_text ON mixed(text_value)')
        self.assertNotEqual(comparison.fingerprint(self.db)['schema_sha256'], changed['schema_sha256'])

    def test_unsupported_blob_and_broken_foreign_key_still_fail(self):
        self.db.execute('UPDATE mixed SET nullable=? WHERE id=1', (b'not-json',))
        with self.assertRaises(TypeError):
            self.legacy_fingerprint()
        with self.assertRaises(TypeError):
            comparison.validate_db(self.db)
        self.db.execute('UPDATE mixed SET nullable=NULL WHERE id=1')
        self.db.execute('CREATE TABLE child (parent_id INTEGER REFERENCES mixed(id))')
        self.db.execute('INSERT INTO child VALUES (999)')
        with self.assertRaisesRegex(ValueError, 'database integrity failed'):
            comparison.validate_db(self.db)


class BuildTimingTests(unittest.TestCase):
    def test_audit_timing_accumulates_without_swallowing_failures(self):
        seconds = {}
        with patch.object(comparison.time, 'perf_counter', side_effect=[1.0, 3.25, 8.0, 8.5]):
            with comparison.audit_timing(seconds, 'stage'):
                pass
            with comparison.audit_timing(seconds, 'stage'):
                pass
        self.assertEqual(seconds, {'stage': 2.75})
        failure = ValueError('independent audit failed')
        with patch.object(comparison.time, 'perf_counter', return_value=10):
            with self.assertRaises(ValueError) as raised:
                with comparison.audit_timing(seconds, 'failed_stage'):
                    raise failure
        self.assertIs(raised.exception, failure)
        self.assertEqual(seconds, {'stage': 2.75})

    def test_invoke_records_subprocess_wall_outside_evidence_and_retains_public(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            work = root / 'candidate'
            retained = root / 'retained' / 'public'
            original = {'phase_seconds': {'cold_build_total': 2},
                        'audit_seconds': {'paged_catalog': 1.5},
                        'evidence': {'proof': {'sha256': 'exact-original-proof'}}}

            def run(args, *, check):
                self.assertIs(check, True)
                self.assertEqual(args[2], '--single')
                self.assertEqual(args[3:8], [str(root), str(root / 'source'), str(root / 'tomoshi'), str(work), 'producer'])
                self.assertEqual(args[-4:-1], ['-', '-', '-'])
                self.assertEqual(args[-1], '2')
                (work / 'public').mkdir(parents=True)
                (work / 'public' / 'data.json').write_text('{"published":true}')
                work.with_suffix('.result.json').write_text(json.dumps(original))

            with patch.object(comparison.subprocess, 'run', side_effect=run) as child, \
                    patch.object(comparison.time, 'perf_counter', side_effect=[10.0, 15.375]):
                result = comparison.invoke(root, root / 'source', root / 'tomoshi', work, 'producer',
                                           retain_public=retained, frozen_lock=root / 'lock.json')
            child.assert_called_once()
            self.assertEqual(result, {**original, 'subprocess_wall_seconds': 5.375})
            self.assertEqual(comparison.evidence_digest(result['evidence']), comparison.evidence_digest(original['evidence']))
            self.assertEqual((retained / 'data.json').read_text(), '{"published":true}')
            self.assertFalse(work.exists())
            self.assertFalse(work.with_suffix('.result.json').exists())

    def test_invoke_propagates_failed_child_without_consuming_stale_success(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            work = root / 'failed'
            work.mkdir()
            output = work.with_suffix('.result.json')
            output.write_text('{"evidence":{"stale":true}}')
            failure = subprocess.CalledProcessError(7, ['child'])
            with patch.object(comparison.subprocess, 'run', side_effect=failure), \
                    patch.object(comparison.time, 'perf_counter', return_value=10):
                with self.assertRaises(subprocess.CalledProcessError) as raised:
                    comparison.invoke(root, root, root, work, 'producer', frozen_lock=root / 'lock.json')
            self.assertIs(raised.exception, failure)
            self.assertTrue(work.is_dir())
            self.assertEqual(output.read_text(), '{"evidence":{"stale":true}}')

    def test_completed_log_keeps_original_phase_only_format(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / 'result.json'
            result = {'phase_seconds': {'cold_build_total': 2.25},
                      'audit_seconds': {'paged_catalog': 1}, 'evidence': {'original': True}}
            args = ['benchmark', '--single', 'repo', 'source', 'tomoshi', 'work', 'producer', str(output),
                    comparison.CURRENT, 'lock.json']
            with patch.object(sys, 'argv', args), patch.object(comparison, 'single', return_value=result), \
                    patch('builtins.print') as completed:
                comparison.main()
            completed.assert_called_once_with('Completed', 'repo', json.dumps(result['phase_seconds']), flush=True)
            self.assertEqual(json.loads(output.read_text()), result)


if __name__ == '__main__':
    unittest.main()
