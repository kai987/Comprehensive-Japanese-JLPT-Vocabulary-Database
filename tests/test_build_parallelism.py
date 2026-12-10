"""Concurrency and cross-job handoff contracts, using small synthetic proofs.

These tests exercise rejection and scheduling behavior, not production-data
equivalence. The complete source workflow independently executes all nine
real builds and persists their actual proofs.
"""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
BENCHMARKS = ROOT / 'benchmarks'
sys.path.insert(0, str(BENCHMARKS))
import build_audit_workers as workers

spec = importlib.util.spec_from_file_location('parallel_build_comparison', BENCHMARKS / 'data-build-performance.py')
comparison = importlib.util.module_from_spec(spec)
spec.loader.exec_module(comparison)


def process_probe(value):
    return os.getpid(), value


def proof_probe(value):
    if value == 'fail':
        raise ValueError('independent worker rejected input')
    return {'proof': hashlib.sha256(str(value).encode()).hexdigest()}


class AuditWorkerTests(unittest.TestCase):
    def test_real_spawn_is_bounded_and_preserves_result_order(self):
        results, wall = workers.run_jobs(list(range(6)), 2, runner=process_probe)
        self.assertEqual([value for _, value in results], list(range(6)))
        self.assertTrue(all(pid != os.getpid() for pid, _ in results))
        self.assertLessEqual(len({pid for pid, _ in results}), 2)
        self.assertGreaterEqual(wall, 0)

    def test_serial_and_spawned_proofs_match_and_failed_future_is_fatal(self):
        serial, _ = workers.run_jobs([1, 2, 3], 1, runner=proof_probe)
        parallel, _ = workers.run_jobs([1, 2, 3], 2, runner=proof_probe)
        self.assertEqual(serial, parallel)
        with self.assertRaisesRegex(ValueError, 'independent worker rejected'):
            workers.run_jobs(['fail', 2], 2, runner=proof_probe)
        for invalid in (0, 3, True):
            with self.subTest(workers=invalid), self.assertRaises(ValueError):
                workers.run_jobs([], invalid)

    def test_group_wall_replaces_overlapping_worker_intervals(self):
        result = {'audit_seconds': {'source_verification': 1, 'japanese_catalog': 7,
                                    'japanese_learning': 3, 'pitch_accent': 2},
                  'audit_groups': {'optional_layers': {
                      'stages': ['japanese_catalog', 'japanese_learning', 'pitch_accent'],
                      'workers': 2, 'wall_seconds': 7.5}}}
        self.assertEqual(comparison.audit_wall_seconds(result), 8.5)
        result['audit_groups']['duplicate'] = {'stages': ['japanese_catalog'], 'wall_seconds': 7}
        with self.assertRaisesRegex(ValueError, 'overlapping'):
            comparison.audit_wall_seconds(result)

    def test_optional_proofs_are_complete_and_timings_stay_separate(self):
        proofs = [('japanese_catalog', {'file_count': 258, 'proof': 'ja'}, 7),
                  ('japanese_learning', {'file_count': 1, 'proof': 'learning'}, 3),
                  ('pitch_accent', {'file_count': 2, 'proof': 'pitch'}, 2)]
        with patch.object(workers, 'run_jobs', return_value=(proofs, 8)):
            evidence, seconds, groups = workers.optional_layer_audits(
                Path('catalog'), ROOT, {'japaneseIndex': 1, 'pitchAccent': 1}, {}, Path('source'), 2)
        self.assertEqual(evidence, {
            'japanese_verification': proofs[0][1],
            'japanese_learning_verification': proofs[1][1],
            'pitch_accent_verification': proofs[2][1]})
        self.assertEqual(sum(seconds.values()), 12)
        self.assertEqual(groups['optional_layers']['wall_seconds'], 8)
        comparison.no_evidence_timings(evidence)
        with self.assertRaisesRegex(ValueError, 'Japanese source proof'):
            workers.optional_layer_audits('catalog', ROOT, {'japaneseIndex': 1}, {}, None, 2)


class StageHandoffTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / 'repo'
        (self.repo / 'scripts').mkdir(parents=True)
        (self.repo / 'scripts/vocab.py').write_text('fixture = True\n')
        (self.repo / 'requirements.txt').write_text('')
        (self.repo / 'ci').mkdir()
        shutil.copyfile(ROOT / 'ci/frozen-source-pair.json', self.repo / 'ci/frozen-source-pair.json')
        lock = json.loads((self.repo / 'ci/frozen-source-pair.json').read_text())
        self.context = {
            'execution_id': '100-1-reviewed-sha', 'candidate_producer': 'a' * 64,
            'baseline_producer': 'b' * 64, 'baseline_commit': comparison.BASELINE,
            'created': lock['created'], 'sources': lock['files'], 'tomoshi_sha256': comparison.TOMOSHI_SHA,
            'code': comparison.code_identity(self.repo), 'runtime': comparison.runtime_identity(), 'audit_workers': 2}
        self.baseline, self.candidate = self.evidence_pair()
        self.records = {name: self.result(name) for name in comparison.SCENARIOS}
        self.state = self.root / 'state'
        self.state.mkdir()
        self.make_cache(self.state / 'layers')
        self.reference = {'schema': 1, 'kind': 'full-source-seed', 'context': self.context,
                          'runs': {name: self.records[name] for name in comparison.SEED_SCENARIOS},
                          'cache_files': comparison.cache_inventory(self.state / 'layers')}
        self.reference_sha = self.write(self.state / 'reference.json', self.reference)

    def write(self, path, value):
        path.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False))
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def make_cache(self, root):
        for index, kind in enumerate(('master', 'examples', 'chinese')):
            layer = root / kind / (str(index + 1) * 64)
            layer.mkdir(parents=True)
            (layer / 'database.sqlite').write_bytes(('synthetic ' + kind).encode())
            (layer / 'layer.json').write_text('{}')

    def evidence_pair(self):
        old_version, version = '1' * 20, '2' * 20
        file = {'bytes': 4, 'sha256': 'c' * 64}
        baseline = {'public_manifest': {'created': self.context['created'], 'snapshot': comparison.SOURCE_SHA,
                                       'entries': comparison.ENTRIES, 'version': old_version},
                    'public_files': {'manifest.json': {'bytes': 2, 'sha256': 'd' * 64},
                                     old_version + '/entries/0.json': file},
                    'master': {'proof': 'master'}, 'examples': {'proof': 'examples'},
                    'chinese_sidecar': {'proof': 'chinese'}, 'translation_statuses': {}, 'note_statuses': {}}
        candidate = copy.deepcopy(baseline)
        candidate['public_manifest']['version'] = version
        candidate['public_files'] = {name.replace(old_version + '/', version + '/'): proof
                                     for name, proof in candidate['public_files'].items()}
        candidate['public_files']['manifest.json'] = {'bytes': 2, 'sha256': 'e' * 64}
        candidate['paging_verification'] = {'files': []}
        ja = version + '/japanese/entries/0.json'
        candidate['public_files'][ja] = dict(file)
        candidate['japanese_verification'] = {'files': [ja]}
        candidate['public_manifest'].update(japaneseIndex=1, japaneseLearning=1,
                                             japaneseLearningEntryCount=1, japaneseLearningNoteCount=1,
                                             pitchAccent=1, pitchAccentEntryCount=1,
                                             pitchAccentPatternCount=1, pitchAccentTargetCount=1)
        learning = version + '/japanese-learning.json'
        candidate['public_files'][learning] = dict(file)
        candidate['japanese_learning_verification'] = {
            'files': [learning], 'file_count': 1,
            'files_sha256': comparison.evidence_digest({learning: file}),
            'counts': {'entry': 1, 'note': 1, 'reviewed': 0}}
        pitch = [version + '/pitch-accent.json', version + '/pitch-accent-sources.json']
        candidate['public_files'].update({name: dict(file) for name in pitch})
        candidate['pitch_accent_verification'] = {
            'files': pitch, 'file_count': 2,
            'files_sha256': comparison.evidence_digest({name: file for name in pitch}),
            'counts': {'entry': 1, 'pattern': 1, 'target': 1}}
        return baseline, candidate

    def result(self, name):
        evidence = copy.deepcopy(self.baseline if name == 'baseline' else self.candidate)
        manifest, files = evidence['public_manifest'], evidence['public_files']
        stages = comparison.BASELINE_AUDIT_KEYS if name == 'baseline' else comparison.AUDIT_KEYS
        result = {'phase_seconds': {'cold_build_total': 10, 'public_export_excluding_tomoshi': 2, 'seal': 1},
                  'audit_seconds': {key: 1 for key in stages}, 'audit_groups': {},
                  'workers': 2, 'cache_check_runs_seconds': [0.1, 0.1, 0.1],
                  'subprocess_wall_seconds': 30, 'sqlite_source_id': self.context['runtime']['sqlite_source_id'],
                  'public_summary': {**{key: manifest[key] for key in ('created', 'snapshot', 'entries', 'version')},
                                     'files': len(files), 'bytes': sum(proof['bytes'] for proof in files.values())},
                  'evidence': evidence, 'export_cache_key': None, 'export_cache_reuse': False}
        if name != 'baseline':
            result['audit_groups'] = {'optional_layers': {
                'stages': ['japanese_catalog', 'japanese_learning', 'pitch_accent'], 'workers': 2, 'wall_seconds': 1.5}}
        result['audit_wall_seconds'] = comparison.audit_wall_seconds(result)
        reuse = dict.fromkeys(('master', 'examples', 'chinese'), name not in ('baseline', 'candidate', 'db-seed'))
        if name == 'db-partial':
            reuse['examples'] = False
        result['layer_reuse'] = reuse
        if name.startswith('json-'):
            result.update(export_cache_key='f' * 64, export_cache_reuse=name == 'json-warm',
                          actual_evidence_sha256=comparison.evidence_digest(evidence), exact_evidence_matches_uncached=True)
        return result

    def args(self):
        return SimpleNamespace(candidate=self.repo, state_dir=self.state, state_sha256=self.reference_sha,
                               execution_id=self.context['execution_id'], audit_workers=2,
                               candidate_producer=None, baseline_producer=None,
                               output=self.root / 'full-build.json')

    def branch(self, stage, context=None):
        return {'schema': 1, 'kind': stage, 'context': copy.deepcopy(context or self.context),
                'reference_sha256': self.reference_sha,
                'runs': {name: copy.deepcopy(self.records[name]) for name in comparison.BRANCH_SCENARIOS[stage]},
                'cache_bytes': {'master': 1, 'examples': 1, 'chinese': 1} if stage == 'db-cache' else 1}

    def prepare_branches(self, db=None, core=None):
        args = self.args()
        args.db_result, args.json_result = self.root / 'db.json', self.root / 'json.json'
        args.db_result_sha256 = self.write(args.db_result, db or self.branch('db-cache'))
        args.json_result_sha256 = self.write(args.json_result, core or self.branch('json-cache'))
        return args

    def test_complete_assembly_retains_all_nine_proofs_and_only_same_runner_percentages(self):
        args = self.prepare_branches()
        with patch('builtins.print'):
            report = comparison.stage_assemble(args)
        self.assertTrue(report['equivalent'])
        self.assertEqual(report['execution']['builds'], 9)
        self.assertEqual(report['execution']['candidate_independent_audits'], 8)
        self.assertTrue(report['execution']['same_runner_cold_pair'])
        self.assertFalse(report['execution']['cache_speedup_comparison'])
        self.assertIn('reduction_percent', report)
        self.assertNotIn('layer_cache_reduction_percent', report)
        self.assertNotIn('export_cache_reduction_percent', report)
        canonical = json.loads((self.root / 'full-build-evidence.json').read_text())
        complete = json.loads((self.root / 'full-build-scenarios.json').read_text())
        self.assertEqual(set(canonical), {'baseline', 'candidate'})
        self.assertEqual(set(complete), set(comparison.SCENARIOS))
        self.assertEqual(complete['baseline'], canonical['baseline'])
        self.assertTrue(all(complete[name] == canonical['candidate'] for name in comparison.SCENARIOS[1:]))
        self.assertEqual(report['scenario_evidence']['sha256'],
                         hashlib.sha256((self.root / 'full-build-scenarios.json').read_bytes()).hexdigest())
        self.assertEqual(set(report['scenario_evidence']['digests']), set(comparison.SCENARIOS))

    def test_wrong_or_partial_branch_never_writes_success(self):
        mutations = {
            'other execution': lambda value: value['context'].__setitem__('execution_id', 'other-run'),
            'other producer': lambda value: value['context'].__setitem__('candidate_producer', '0' * 64),
            'other runtime': lambda value: value['context']['runtime'].__setitem__('sqlite_source_id', 'other'),
            'other reference': lambda value: value.__setitem__('reference_sha256', '0' * 64),
            'missing scenario': lambda value: value['runs'].pop('json-corrupt'),
            'empty branch': lambda value: value['runs'].clear(),
            'unexpected scenario': lambda value: value['runs'].__setitem__('extra', value['runs']['json-warm']),
            'changed proof': lambda value: value['runs']['json-corrupt']['evidence']['master'].__setitem__('proof', 'changed'),
            'miss reported hit': lambda value: value['runs']['json-missing'].__setitem__('export_cache_reuse', True),
            'changed cache key': lambda value: value['runs']['json-corrupt'].__setitem__('export_cache_key', '0' * 64),
            'missing audit': lambda value: value['runs']['json-warm']['audit_seconds'].pop('pitch_accent'),
            'overlapping total': lambda value: value['runs']['json-warm'].__setitem__('audit_wall_seconds', 100),
        }
        for name, change in mutations.items():
            with self.subTest(case=name):
                branch = self.branch('json-cache')
                change(branch)
                args = self.prepare_branches(core=branch)
                with self.assertRaises((ValueError, KeyError)):
                    comparison.stage_assemble(args)
                self.assertFalse(args.output.exists())
                self.assertFalse((self.root / 'full-build-evidence.json').exists())

    def test_reference_rejects_changed_code_and_unexpected_source_identity(self):
        args = self.args()
        (self.repo / 'scripts/vocab.py').write_text('fixture = False\n')
        with self.assertRaisesRegex(ValueError, 'code/producer inputs'):
            comparison.load_reference(args, verify_inputs=False)
        (self.repo / 'scripts/vocab.py').write_text('fixture = True\n')
        changed = copy.deepcopy(self.reference)
        changed['context']['sources']['JMdict_NG.gz']['sha256'] = '0' * 64
        args.state_sha256 = self.write(self.state / 'reference.json', changed)
        with self.assertRaisesRegex(ValueError, 'frozen source'):
            comparison.load_reference(args, verify_inputs=False)

    def test_cache_copies_are_independent_and_reject_changed_or_extra_files(self):
        source = self.state / 'layers'
        expected = self.reference['cache_files']
        first, second = self.root / 'first', self.root / 'second'
        comparison.clone_cache(source, first, expected)
        comparison.clone_cache(source, second, expected)
        path = next(name for name in expected if name.startswith('examples/') and name.endswith('.sqlite'))
        self.assertNotEqual((source / path).stat().st_ino, (first / path).stat().st_ino)
        shutil.rmtree(first / 'examples')
        self.assertEqual(comparison.cache_inventory(second), expected)
        self.assertEqual(comparison.cache_inventory(source), expected)
        (source / path).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'checksum mismatch'):
            comparison.clone_cache(source, self.root / 'bad', expected)
        (source / 'extra').write_text('unexpected')
        with self.assertRaisesRegex(ValueError, 'three-layer'):
            comparison.cache_inventory(source)

    def test_stage_sha_json_duplicates_and_nonfinite_values_are_rejected(self):
        path = self.root / 'invalid.json'
        for raw in (b'{"same":1,"same":2}', b'{"number":1e999}', b'{"number":NaN}'):
            path.write_bytes(raw)
            with self.assertRaises(ValueError):
                comparison.read_record(path, hashlib.sha256(raw).hexdigest())
        path.write_text('{}')
        with self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
            comparison.read_record(path, '0' * 64)

    def test_cache_scenario_order_and_actual_missing_corrupt_fault_injection(self):
        args = self.args()
        args.work = self.root / 'work'; args.work.mkdir()
        args.candidate_producer = self.context['candidate_producer']
        layers = args.work / 'layers'
        self.make_cache(layers)
        db_calls = []
        def db_run(_args, name, *_pos, **_kwargs):
            db_calls.append(name)
            if name == 'db-warm':
                self.assertTrue((layers / 'examples').is_dir())
            else:
                self.assertFalse((layers / 'examples').exists())
            return copy.deepcopy(self.records[name])
        with patch.object(comparison, 'run_build', side_effect=db_run):
            result = comparison.db_builds(args, layers, self.candidate, self.context, ('db-warm', 'db-partial'))
        self.assertEqual(db_calls, ['db-warm', 'db-partial'])
        self.assertEqual(set(result), {'db-warm', 'db-partial'})
        core_calls = []
        key = 'f' * 64
        target = args.work / 'export-core' / key / 'entries/0.json'
        def json_run(_args, name, *_pos, **_kwargs):
            core_calls.append(name)
            if name in ('json-seed', 'json-missing'):
                self.assertFalse(target.exists())
            elif name == 'json-warm':
                self.assertEqual(target.read_bytes(), b'[]')
            else:
                self.assertEqual(target.read_bytes(), b'[]\n')
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b'[]')
            return copy.deepcopy(self.records[name])
        with patch.object(comparison, 'run_build', side_effect=json_run):
            result, size = comparison.json_builds(args, layers, self.candidate, self.context)
        self.assertEqual(core_calls, list(comparison.BRANCH_SCENARIOS['json-cache']))
        self.assertEqual(set(result), set(core_calls))
        self.assertEqual(size, 2)


if __name__ == '__main__':
    unittest.main()
