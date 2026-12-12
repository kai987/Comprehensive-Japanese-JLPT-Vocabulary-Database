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
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import export_cache
from tests import test_public_catalog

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


def profile_fixture(proof, files=None, version=None):
    from japanese_catalog_audit import PROFILE_COUNTERS, PROFILE_PHASES
    counters = dict.fromkeys(PROFILE_COUNTERS, 0)
    counters.update(core_entries=proof.get('core_entries_checked', 0),
                    core_senses=proof.get('core_entries_checked', 0),
                    source_records=proof.get('source_records_checked', 0),
                    japanese_buckets=256 if proof['file_count'] else 0,
                    core_files_read=sum(path.startswith(version + '/entries/') for path in files)
                    if files is not None and proof['file_count'] else 0)
    return {'schema': 1, 'total_seconds': 0.5, 'counters': counters,
            'phases_seconds': {**dict.fromkeys(PROFILE_PHASES, 0.0), 'orchestration': 0.5}}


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
        profile = profile_fixture({'file_count': 258})
        proofs = [('japanese_catalog', {'file_count': 258, 'proof': 'ja'}, 7, profile),
                  ('japanese_learning', {'file_count': 1, 'proof': 'learning'}, 3, {}),
                  ('pitch_accent', {'file_count': 2, 'proof': 'pitch'}, 2, {})]
        profiles = {}
        with patch.object(workers, 'run_jobs', return_value=(proofs, 8)):
            evidence, seconds, groups = workers.optional_layer_audits(
                Path('catalog'), ROOT, {'japaneseIndex': 1, 'pitchAccent': 1}, {}, Path('source'), 2,
                profiles=profiles)
        self.assertEqual(evidence, {
            'japanese_verification': proofs[0][1],
            'japanese_learning_verification': proofs[1][1],
            'pitch_accent_verification': proofs[2][1]})
        self.assertEqual(sum(seconds.values()), 12)
        self.assertEqual(groups['optional_layers']['wall_seconds'], 8)
        self.assertEqual(profiles, {'japanese_catalog': profile})
        comparison.no_evidence_timings(evidence)
        with self.assertRaisesRegex(ValueError, 'Japanese source proof'):
            workers.optional_layer_audits('catalog', ROOT, {'japaneseIndex': 1}, {}, None, 2)

    def test_diagnostics_cannot_escape_failed_workers_or_contaminate_proofs(self):
        profiles = {}
        with patch.object(workers, 'run_jobs', side_effect=ValueError('worker rejected')):
            with self.assertRaisesRegex(ValueError, 'worker rejected'):
                workers.optional_layer_audits('catalog', ROOT, {'japaneseIndex': 1}, {}, 'source',
                                             profiles=profiles)
        self.assertEqual(profiles, {})
        with self.assertRaisesRegex(ValueError, 'must start as an empty dictionary'):
            workers.optional_layer_audits('catalog', ROOT, {}, {}, None, profiles={'old': {}})
        for key in ('audit_profiles', 'phases_seconds', 'total_seconds'):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'timings leaked'):
                comparison.no_evidence_timings({'nested': {key: {}}})

    def test_profile_rejects_impossible_intervals_types_and_scope(self):
        from japanese_catalog_audit import PROFILE_COUNTERS, PROFILE_PHASES
        self.assertEqual(workers.PROFILE_PHASES, PROFILE_PHASES)
        self.assertEqual(workers.PROFILE_COUNTERS, PROFILE_COUNTERS)
        proof = {'file_count': 258, 'core_entries_checked': 2, 'source_records_checked': 1}
        original = profile_fixture(proof, {'v/entries/0.json': {}}, 'v')
        workers.validate_japanese_profile(original, 1, proof, {'v/entries/0.json': {}}, 'v')
        cases = {
            'NaN time': lambda p: p['phases_seconds'].__setitem__('core_reconstruction', float('nan')),
            'boolean time': lambda p: p['phases_seconds'].__setitem__('core_reconstruction', True),
            'missing phase': lambda p: p['phases_seconds'].pop('core_reconstruction'),
            'overlap': lambda p: p['phases_seconds'].__setitem__('core_reconstruction', 0.25),
            'worker interval': lambda p: p.update(total_seconds=2, phases_seconds={
                **p['phases_seconds'], 'orchestration': 2}),
            'missing bucket': lambda p: p['counters'].__setitem__('japanese_buckets', 255),
            'core count': lambda p: p['counters'].__setitem__('core_entries', 1),
            'core files': lambda p: p['counters'].__setitem__('core_files_read', 0),
            'bool schema': lambda p: p.__setitem__('schema', True),
            'unbounded source cache': lambda p: p['counters'].__setitem__('source_pos_computations', 2),
            'repeated target': lambda p: p['counters'].__setitem__('target_projection_computations', 3),
        }
        for label, mutate in cases.items():
            profile = copy.deepcopy(original)
            mutate(profile)
            with self.subTest(label=label), self.assertRaisesRegex(ValueError, 'Japanese audit profile'):
                workers.validate_japanese_profile(profile, 1, proof, {'v/entries/0.json': {}}, 'v')

    def test_stage_profile_validation_is_independent_of_repository_import_path(self):
        script = '''
import json
import sys
sys.path.insert(0, sys.argv[1])
import build_audit_workers as workers
profile = json.loads(sys.argv[2])
workers.validate_japanese_profile(profile, 1.0, {'file_count': 0}, {}, 'version')
assert 'scripts' not in sys.modules
assert 'japanese_catalog_audit' not in sys.modules
'''
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [sys.executable, '-I', '-c', script, str(BENCHMARKS),
                 json.dumps(profile_fixture({'file_count': 0}))],
                cwd=directory, capture_output=True, text=True, check=False,
            )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class StageHandoffTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        # A real, tiny production export cache exercises the handoff format.
        # Only source volume and build subprocesses are synthetic here.
        self.fixture = test_public_catalog.PublicCatalogTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.core = self.fixture.root / self.fixture.version
        self.core_summary = {name: copy.deepcopy(self.fixture.m[name]) for name in export_cache.SUMMARY_FIELDS}
        self.core_identity = {'schema': 1, 'kind': 'stable-public-core',
                              'layers': dict.fromkeys(export_cache.LAYERS, 'a' * 64),
                              'code': {'scripts/catalog_core.py': 'b' * 64}}
        self.cache_key = export_cache.fingerprint(self.core_identity)
        count = patch.object(comparison, 'ENTRIES', self.core_summary['entries'])
        count.start(); self.addCleanup(count.stop)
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
        self.reference = {'schema': comparison.STAGE_SCHEMA, 'kind': 'full-source-seed', 'context': self.context,
                          'runs': {name: self.records[name] for name in comparison.SEED_SCENARIOS},
                          'cache_files': comparison.cache_inventory(self.state / 'layers'),
                          'stage_inputs': {'cold': '5' * 64, 'db-seed': '6' * 64}}
        self.reference_sha = self.write(self.state / 'reference.json', self.reference)
        self.json_state = self.root / 'json-state'
        self.populate_core(self.json_state / 'export-core')
        self.snapshot = comparison.snapshot_tools().describe(
            self.json_state / 'export-core', self.cache_key,
            execution_id=self.context['execution_id'], db_seed_sha256=self.reference['stage_inputs']['db-seed'])
        self.snapshot_sha = self.write(self.json_state / 'snapshot.json', self.snapshot)
        self.cache_bytes = sum(proof['bytes'] for proof in self.snapshot['files'].values())

    def write(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False))
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def populate_core(self, path):
        export_cache.ExportCache(path, self.core_identity).store_from(self.core, self.core_summary)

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
        candidate['japanese_verification'] = {'files': [ja], 'file_count': 1,
                                             'core_entries_checked': comparison.ENTRIES,
                                             'source_records_checked': 1}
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
            result['audit_profiles'] = {'japanese_catalog': profile_fixture(
                evidence['japanese_verification'], files, manifest['version'])}
        result['audit_wall_seconds'] = comparison.audit_wall_seconds(result)
        reuse = dict.fromkeys(('master', 'examples', 'chinese'), name not in ('baseline', 'candidate', 'db-seed'))
        if name == 'db-partial':
            reuse['examples'] = False
        result['layer_reuse'] = reuse
        if name.startswith('json-'):
            result.update(export_cache_key=self.cache_key, export_cache_reuse=name == 'json-warm',
                          actual_evidence_sha256=comparison.evidence_digest(evidence), exact_evidence_matches_uncached=True)
        return result

    def args(self):
        return SimpleNamespace(candidate=self.repo, state_dir=self.state, state_sha256=self.reference_sha,
                               execution_id=self.context['execution_id'], audit_workers=2,
                               candidate_producer=None, baseline_producer=None,
                               db_state_dir=self.state, json_state_dir=self.json_state,
                               output=self.root / 'full-build.json')

    def branch(self, stage, *, seed_sha=None):
        result = {'schema': comparison.STAGE_SCHEMA, 'kind': stage, 'context': copy.deepcopy(self.context),
                  'reference_sha256': self.reference_sha,
                  'runs': {name: copy.deepcopy(self.records[name]) for name in comparison.BRANCH_SCENARIOS[stage]},
                  'cache_bytes': {'master': 1, 'examples': 1, 'chinese': 1} if stage == 'db-cache' else self.cache_bytes}
        if stage != 'db-cache':
            result['snapshot_sha256'] = self.snapshot_sha
        if stage == 'json-seed':
            result['kind'] = 'json-seed-pending'
            result.pop('reference_sha256')
            result['context'].pop('baseline_producer')
            result['db_seed_sha256'] = self.reference['stage_inputs']['db-seed']
            result['runs']['json-seed']['exact_evidence_matches_uncached'] = None
        if stage in ('json-warm', 'json-recovery'):
            result['json_seed_sha256'] = seed_sha
        return result

    def prepare_branches(self, *, db=None, seed=None, warm=None, recovery=None):
        args = self.args()
        args.db_result, args.json_seed_result = self.root / 'db.json', self.root / 'json-seed.json'
        args.json_warm_result, args.json_recovery_result = self.root / 'warm.json', self.root / 'recovery.json'
        args.json_snapshot, args.json_snapshot_sha256 = self.json_state / 'snapshot.json', self.snapshot_sha
        args.db_result_sha256 = self.write(args.db_result, self.branch('db-cache') if db is None else db)
        args.json_seed_result_sha256 = self.write(args.json_seed_result, self.branch('json-seed') if seed is None else seed)
        args.json_warm_result_sha256 = self.write(args.json_warm_result,
            self.branch('json-warm', seed_sha=args.json_seed_result_sha256) if warm is None else warm)
        args.json_recovery_result_sha256 = self.write(args.json_recovery_result,
            self.branch('json-recovery', seed_sha=args.json_seed_result_sha256) if recovery is None else recovery)
        return args

    def build_args(self, stage):
        args = self.args()
        args.stage, args.work = stage, self.root / ('work-' + stage)
        args.work.mkdir()
        args.output = self.root / stage / 'result.json'
        args.baseline = self.root / 'baseline'
        args.candidate_producer = self.context['candidate_producer']
        args.baseline_producer = self.context['baseline_producer']
        args.source, args.tomoshi = self.root / 'source', self.root / 'tomoshi.db'
        args.japanese_sources, args.frozen_lock = self.root / 'japanese', self.repo / 'ci/frozen-source-pair.json'
        args.retain_candidate = None
        return args

    def context_for(self, _args, _baseline_producer=None, *, include_baseline=True):
        context = copy.deepcopy(self.context)
        if not include_baseline:
            context.pop('baseline_producer')
        return context

    def simulated_build(self, calls):
        def run(_args, name, *_pos, **options):
            calls.append(name)
            layers, cores = options.get('layers'), options.get('cores')
            if name == 'db-seed':
                self.assertFalse(layers.exists())
                self.make_cache(layers)
            elif name == 'db-partial':
                self.assertFalse((layers / 'examples').exists())
                shutil.copytree(self.state / 'layers/examples', layers / 'examples')
            elif name.startswith('json-'):
                target = cores / self.cache_key / 'entries/1.json'
                original = (self.core / 'entries/1.json').read_bytes()
                if name in ('json-seed', 'json-missing'):
                    self.assertFalse(target.exists())
                else:
                    self.assertEqual(target.read_bytes(), original + (b'\n' if name == 'json-corrupt' else b''))
                if name != 'json-warm':
                    self.populate_core(cores)
            return copy.deepcopy(self.records[name])
        return run

    def join_args(self, *, cold=None, pending=None, suffix='join'):
        args = self.args()
        args.state_dir = self.root / suffix
        args.cold_result, args.db_seed_result = self.root / 'cold.json', self.root / 'db-seed.json'
        if cold is None:
            cold = {'schema': comparison.STAGE_SCHEMA, 'kind': 'cold-pair', 'context': copy.deepcopy(self.context),
                    'runs': {name: copy.deepcopy(self.records[name]) for name in comparison.COLD_SCENARIOS}}
        if pending is None:
            pending = {'schema': comparison.STAGE_SCHEMA, 'kind': 'db-seed-pending',
                       'context': self.context_for(args, include_baseline=False),
                       'runs': {'db-seed': copy.deepcopy(self.records['db-seed'])},
                       'cache_files': copy.deepcopy(self.reference['cache_files'])}
        args.cold_result_sha256 = self.write(args.cold_result, cold)
        args.db_seed_result_sha256 = self.write(args.db_seed_result, pending)
        return args

    def test_complete_assembly_retains_all_nine_proofs_and_only_same_runner_percentages(self):
        args = self.prepare_branches()
        with patch('builtins.print'):
            report = comparison.stage_assemble(args)
        self.assertTrue(report['equivalent'])
        self.assertEqual(report['execution']['builds'], 9)
        self.assertEqual(report['execution']['candidate_independent_audits'], 8)
        self.assertEqual(report['execution']['topology'], 'early-json-seed')
        self.assertEqual(set(report['execution']['stage_inputs']),
                         {'cold', 'db-seed', 'seed', 'db-cache', 'json-seed', 'json-snapshot',
                          'json-warm', 'json-recovery'})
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
        # Authority is derived only in memory after the cold comparison. The
        # externally SHA-bound pending file must never be rewritten to success.
        pending = json.loads(args.json_seed_result.read_text())
        self.assertIsNone(pending['runs']['json-seed']['exact_evidence_matches_uncached'])
        self.assertTrue(report['export_cache_scenarios']['seed']['exact_evidence_matches_uncached'])
        self.assertEqual(args.json_seed_result_sha256,
                         hashlib.sha256(args.json_seed_result.read_bytes()).hexdigest())

    def test_wrong_or_partial_branch_never_writes_success(self):
        mutations = {
            'other execution': lambda value: value['context'].__setitem__('execution_id', 'other-run'),
            'other producer': lambda value: value['context'].__setitem__('candidate_producer', '0' * 64),
            'other runtime': lambda value: value['context']['runtime'].__setitem__('sqlite_source_id', 'other'),
            'other reference': lambda value: value.__setitem__('reference_sha256', '0' * 64),
            'missing scenario': lambda value: value['runs'].pop('json-corrupt'),
            'empty branch': lambda value: value['runs'].clear(),
            'unexpected scenario': lambda value: value['runs'].__setitem__('json-warm', value['runs']['json-missing']),
            'changed proof': lambda value: value['runs']['json-corrupt']['evidence']['master'].__setitem__('proof', 'changed'),
            'miss reported hit': lambda value: value['runs']['json-missing'].__setitem__('export_cache_reuse', True),
            'changed cache key': lambda value: value['runs']['json-corrupt'].__setitem__('export_cache_key', '0' * 64),
            'missing audit': lambda value: value['runs']['json-missing']['audit_seconds'].pop('pitch_accent'),
            'missing profile': lambda value: value['runs']['json-corrupt'].pop('audit_profiles'),
            'profile disagreement': lambda value: value['runs']['json-corrupt']['audit_profiles'][
                'japanese_catalog']['counters'].__setitem__('core_entries', 0),
            'overlapping total': lambda value: value['runs']['json-missing'].__setitem__('audit_wall_seconds', 100),
            'different JSON seed': lambda value: value.__setitem__('json_seed_sha256', '0' * 64),
            'different JSON snapshot': lambda value: value.__setitem__('snapshot_sha256', '0' * 64),
            'wrong cache size': lambda value: value.__setitem__('cache_bytes', 1),
            'boolean schema': lambda value: value.__setitem__('schema', True),
        }
        for name, change in mutations.items():
            with self.subTest(case=name):
                args = self.prepare_branches()
                branch = self.branch('json-recovery', seed_sha=args.json_seed_result_sha256)
                change(branch)
                args.json_recovery_result_sha256 = self.write(args.json_recovery_result, branch)
                with self.assertRaises((ValueError, KeyError)):
                    comparison.stage_assemble(args)
                self.assertFalse(args.output.exists())
                self.assertFalse((self.root / 'full-build-evidence.json').exists())

    def test_cold_and_pending_db_join_uses_external_digests_without_building(self):
        args = self.join_args()
        with patch.object(comparison, 'run_build', side_effect=AssertionError('join cannot build')), patch('builtins.print'):
            comparison.stage_seed(args)
        reference = json.loads((args.state_dir / 'reference.json').read_text())
        self.assertEqual(reference['context'], self.context)
        self.assertEqual(set(reference['runs']), set(comparison.SEED_SCENARIOS))
        self.assertEqual(reference['stage_inputs'], {'cold': args.cold_result_sha256,
                                                    'db-seed': args.db_seed_result_sha256})
        self.assertFalse((args.state_dir / 'layers').exists())

    def test_pending_db_cannot_supply_its_own_comparison_authority(self):
        args = self.build_args('db-seed')
        args.state_dir = self.root / 'pending-state'
        changed = copy.deepcopy(self.records['db-seed'])
        changed['evidence']['master']['proof'] = 'different independent DB result'
        def build(_args, _name, *_pos, **options):
            self.make_cache(options['layers'])
            return changed
        with patch.object(comparison, 'input_context', side_effect=self.context_for), \
             patch.object(comparison, 'run_build', side_effect=build), patch('builtins.print'):
            comparison.stage_db_seed(args)
        pending = json.loads(args.output.read_text())
        self.assertNotIn('baseline_producer', pending['context'])
        self.assertNotIn('equivalent', pending)
        self.assertNotIn('exact_evidence_matches_uncached', pending['runs']['db-seed'])
        joined = self.join_args(pending=pending)
        with self.assertRaisesRegex(ValueError, 'complete candidate evidence differs'):
            comparison.stage_seed(joined)
        self.assertFalse((joined.state_dir / 'reference.json').exists())

    def test_join_rejects_mixed_context_incomplete_inventory_and_nonexact_proofs(self):
        mutations = {
            'execution': lambda value: value['context'].__setitem__('execution_id', 'another-run'),
            'producer': lambda value: value['context'].__setitem__('candidate_producer', '0' * 64),
            'runtime': lambda value: value['context']['runtime'].__setitem__('python', 'another-runtime'),
            'source': lambda value: value['context']['sources']['JMdict_NG.gz'].__setitem__('sha256', '0' * 64),
            'code': lambda value: value['context']['code']['ci_helpers']['cache_snapshot.py'].__setitem__('sha256', '0' * 64),
            'unexpected baseline field': lambda value: value['context'].__setitem__('baseline_producer', 'b' * 64),
            'missing producer': lambda value: value['context'].pop('candidate_producer'),
            'partial inventory': lambda value: value['cache_files'].pop(next(iter(value['cache_files']))),
            'extra run': lambda value: value['runs'].__setitem__('candidate', self.records['candidate']),
            'changed proof': lambda value: value['runs']['db-seed']['evidence']['master'].__setitem__('proof', 'other'),
            # Python considers True == 1. Canonical comparison must reject it.
            'bool-int proof': lambda value: value['runs']['db-seed']['evidence']['public_manifest'].__setitem__('japaneseIndex', True),
        }
        for index, (name, mutation) in enumerate(mutations.items()):
            with self.subTest(case=name):
                args = self.join_args(suffix='join-' + str(index))
                pending = json.loads(args.db_seed_result.read_text())
                mutation(pending)
                args.db_seed_result_sha256 = self.write(args.db_seed_result, pending)
                with self.assertRaises((ValueError, KeyError)):
                    comparison.stage_seed(args)
                self.assertFalse((args.state_dir / 'reference.json').exists())
        for field in ('cold_result_sha256', 'db_seed_result_sha256'):
            args = self.join_args(suffix='digest-' + field)
            setattr(args, field, '0' * 64)
            with self.subTest(digest=field), self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
                comparison.stage_seed(args)

    def test_assembly_requires_every_external_result_and_snapshot_digest(self):
        for field in ('state_sha256', 'db_result_sha256', 'json_seed_result_sha256', 'json_snapshot_sha256',
                      'json_warm_result_sha256', 'json_recovery_result_sha256'):
            args = self.prepare_branches()
            setattr(args, field, '0' * 64)
            with self.subTest(digest=field), self.assertRaisesRegex(ValueError, 'SHA-256 mismatch|digest differs'):
                comparison.stage_assemble(args)
            self.assertFalse(args.output.exists())
        for field in ('db_result', 'json_seed_result', 'json_snapshot', 'json_warm_result', 'json_recovery_result'):
            args = self.prepare_branches()
            setattr(args, field, self.root / 'absent.json')
            with self.subTest(missing=field), self.assertRaisesRegex(ValueError, 'missing'):
                comparison.stage_assemble(args)
            self.assertFalse(args.output.exists())

    def test_json_seed_requires_complete_proof_and_snapshot_binding(self):
        mutations = {
            'execution': lambda value: value['context'].__setitem__('execution_id', 'other'),
            'DB parent': lambda value: value.__setitem__('db_seed_sha256', '0' * 64),
            'legacy reference': lambda value: value.__setitem__('reference_sha256', self.reference_sha),
            'premature authority': lambda value: value['runs']['json-seed'].__setitem__('exact_evidence_matches_uncached', True),
            'unexpected baseline authority': lambda value: value['context'].__setitem__('baseline_producer', 'b' * 64),
            'old stage schema': lambda value: value.__setitem__('schema', 2),
            'snapshot': lambda value: value.__setitem__('snapshot_sha256', '0' * 64),
            'key': lambda value: value['runs']['json-seed'].__setitem__('export_cache_key', '0' * 64),
            'proof': lambda value: value['runs']['json-seed']['evidence']['master'].__setitem__('proof', 'different'),
            'missing audit': lambda value: value['runs']['json-seed']['audit_seconds'].pop('japanese_catalog'),
            'extra scenario': lambda value: value['runs'].__setitem__('json-warm', self.records['json-warm']),
            'empty runs': lambda value: value['runs'].clear(),
            'bad size': lambda value: value.__setitem__('cache_bytes', True),
        }
        for name, mutation in mutations.items():
            with self.subTest(case=name):
                seed = self.branch('json-seed')
                mutation(seed)
                args = self.prepare_branches(seed=seed)
                with self.assertRaises((ValueError, KeyError)):
                    comparison.stage_assemble(args)
                self.assertFalse(args.output.exists())
        snapshot = copy.deepcopy(self.snapshot)
        snapshot['execution_id'] = 'other'
        self.snapshot_sha = self.write(self.json_state / 'snapshot.json', snapshot)
        args = self.prepare_branches()
        with self.assertRaisesRegex(ValueError, 'another execution or'):
            comparison.stage_assemble(args)
        self.assertFalse(args.output.exists())

    def test_distributed_stages_preserve_nine_builds_and_isolated_json_recovery(self):
        calls = []
        cold, db = self.build_args('cold'), self.build_args('db-seed')
        db.state_dir = self.root / 'dag-db-state'
        with patch.object(comparison, 'input_context', side_effect=self.context_for), \
             patch.object(comparison, 'run_build', side_effect=self.simulated_build(calls)), patch('builtins.print'):
            comparison.stage_db_seed(db)
            early = self.build_args('json-seed')
            early.state_dir = early.state_sha256 = None
            early.db_state_dir, early.db_seed_result = db.state_dir, db.output
            early.db_seed_result_sha256 = hashlib.sha256(db.output.read_bytes()).hexdigest()
            early.json_state_dir = self.root / 'dag-json-state'
            # Complete JSON seed before the cold pair or any strict reference
            # exists. Its summary is explicitly pending, never self-approved.
            with patch.object(comparison, 'load_reference', side_effect=AssertionError('early seed cannot load reference')):
                comparison.stage_json_seed(early)
            self.assertEqual(calls, ['db-seed', 'json-seed'])
            pending = json.loads(early.output.read_text())
            self.assertEqual(pending['kind'], 'json-seed-pending')
            self.assertIsNone(pending['runs']['json-seed']['exact_evidence_matches_uncached'])
            self.assertNotIn('baseline_producer', pending['context'])
            self.assertNotIn('reference_sha256', pending)
            comparison.stage_cold(cold)
            self.assertEqual(calls[-2:], ['baseline', 'candidate'])
            join = self.args()
            join.state_dir = self.root / 'dag-reference'
            join.cold_result, join.db_seed_result = cold.output, db.output
            join.cold_result_sha256 = hashlib.sha256(cold.output.read_bytes()).hexdigest()
            join.db_seed_result_sha256 = early.db_seed_result_sha256
            comparison.stage_seed(join)
            reference_sha = hashlib.sha256((join.state_dir / 'reference.json').read_bytes()).hexdigest()
            branch_args = {'json-seed': early}
            for stage in ('db-cache', 'json-warm', 'json-recovery'):
                args = self.build_args(stage)
                args.state_dir, args.state_sha256, args.db_state_dir = join.state_dir, reference_sha, db.state_dir
                args.json_state_dir = early.json_state_dir
                if stage == 'db-cache':
                    comparison.stage_db_cache(args)
                else:
                    args.json_seed_result = early.output
                    args.json_seed_result_sha256 = hashlib.sha256(early.output.read_bytes()).hexdigest()
                    args.json_snapshot = args.json_state_dir / 'snapshot.json'
                    args.json_snapshot_sha256 = hashlib.sha256(args.json_snapshot.read_bytes()).hexdigest()
                    comparison.stage_json_branch(args)
                branch_args[stage] = args
            assembled = self.args()
            assembled.state_dir, assembled.state_sha256 = join.state_dir, reference_sha
            for field, stage in (('db_result', 'db-cache'), ('json_seed_result', 'json-seed'),
                                 ('json_warm_result', 'json-warm'), ('json_recovery_result', 'json-recovery')):
                path = branch_args[stage].output
                setattr(assembled, field, path)
                setattr(assembled, field + '_sha256', hashlib.sha256(path.read_bytes()).hexdigest())
            assembled.json_snapshot = self.root / 'dag-json-state/snapshot.json'
            assembled.json_snapshot_sha256 = hashlib.sha256(assembled.json_snapshot.read_bytes()).hexdigest()
            report = comparison.stage_assemble(assembled)
        self.assertEqual(calls, ['db-seed', 'json-seed', 'baseline', 'candidate', 'db-warm',
                                 'db-partial', 'json-warm', 'json-missing', 'json-corrupt'])
        self.assertEqual(set(calls), set(comparison.SCENARIOS))
        self.assertEqual(report['execution']['candidate_independent_audits'], 8)
        self.assertTrue(report['export_cache_scenarios']['seed']['exact_evidence_matches_uncached'])
        self.assertEqual(json.loads(early.output.read_text()), pending)
        snapshot = json.loads(assembled.json_snapshot.read_text())
        self.assertEqual(snapshot['parent'], {'kind': 'db-seed-pending', 'sha256': early.db_seed_result_sha256})
        shared = self.root / 'dag-json-state/export-core'
        for directory in (shared, branch_args['json-warm'].work / 'export-core',
                          branch_args['json-recovery'].work / 'export-core'):
            self.assertEqual(comparison.snapshot_tools().inventory(directory, self.cache_key), snapshot['files'])
        leaf = self.cache_key + '/entries/1.json'
        self.assertNotEqual((shared / leaf).stat().st_ino,
                            (branch_args['json-recovery'].work / 'export-core' / leaf).stat().st_ino)

    def test_pending_json_rejected_before_consumption_when_cold_proof_differs(self):
        join = self.join_args(suffix='strict-json-reference')
        early = self.build_args('json-seed')
        early.state_dir = early.state_sha256 = None
        early.db_seed_result, early.db_seed_result_sha256 = join.db_seed_result, join.db_seed_result_sha256
        early.json_state_dir = self.root / 'early-unmatched-json'
        calls = []
        normal_build = self.simulated_build(calls)
        def changed_build(*args, **kwargs):
            result = normal_build(*args, **kwargs)
            result['evidence']['master']['proof'] = 'independently audited but different from cold'
            return result
        with patch.object(comparison, 'input_context', side_effect=self.context_for), \
             patch.object(comparison, 'run_build', side_effect=changed_build), patch('builtins.print'):
            comparison.stage_json_seed(early)
            comparison.stage_seed(join)
        self.assertEqual(calls, ['json-seed'])
        raw = early.output.read_bytes()
        pending = json.loads(raw)
        self.assertIsNone(pending['runs']['json-seed']['exact_evidence_matches_uncached'])
        self.assertEqual(pending['runs']['json-seed']['actual_evidence_sha256'],
                         comparison.evidence_digest(pending['runs']['json-seed']['evidence']))
        for stage in ('json-warm', 'json-recovery'):
            consumer = self.build_args(stage)
            consumer.state_dir = join.state_dir
            consumer.state_sha256 = hashlib.sha256((join.state_dir / 'reference.json').read_bytes()).hexdigest()
            consumer.json_state_dir, consumer.json_seed_result = early.json_state_dir, early.output
            consumer.json_seed_result_sha256 = hashlib.sha256(raw).hexdigest()
            consumer.json_snapshot = early.json_state_dir / 'snapshot.json'
            consumer.json_snapshot_sha256 = hashlib.sha256(consumer.json_snapshot.read_bytes()).hexdigest()
            with patch.object(comparison, 'input_context', side_effect=self.context_for), \
                 patch.object(comparison, 'run_build', side_effect=AssertionError('consumer must not build')), \
                 patch.object(comparison, 'branch_layers', side_effect=AssertionError('unaccepted seed cannot copy caches')), \
                 self.subTest(stage=stage), self.assertRaisesRegex(ValueError, 'complete candidate evidence differs'):
                comparison.stage_json_branch(consumer)
            self.assertFalse(consumer.output.exists())
            self.assertFalse((consumer.work / 'export-core').exists())
        self.assertEqual(early.output.read_bytes(), raw)

    def test_pending_json_cannot_run_consumers_without_strict_reference(self):
        for stage in ('json-warm', 'json-recovery'):
            args = self.build_args(stage)
            args.state_dir = self.root / 'not-joined'
            with patch.object(comparison, 'run_build', side_effect=AssertionError('missing authority cannot build')), \
                 patch.object(comparison, 'branch_layers', side_effect=AssertionError('missing authority cannot copy')), \
                 self.subTest(stage=stage), self.assertRaisesRegex(ValueError, 'missing'):
                comparison.stage_json_branch(args)
            self.assertFalse(args.output.exists())

    def test_all_entrypoint_retains_sequential_scenarios_and_same_runner_percentages(self):
        args, calls = self.build_args('all'), []
        with patch.object(comparison, 'input_context', side_effect=self.context_for), \
             patch.object(comparison, 'run_build', side_effect=self.simulated_build(calls)), patch('builtins.print'):
            report = comparison.run_all(args)
        self.assertEqual(calls, list(comparison.SCENARIOS))
        self.assertEqual(report['execution']['topology'], 'same-runner-sequential')
        self.assertTrue(report['execution']['cache_speedup_comparison'])
        self.assertEqual(report['execution']['stage_inputs'], {})
        self.assertIn('layer_cache_reduction_percent', report)
        self.assertIn('export_cache_reduction_percent', report)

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
        key = self.cache_key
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
        self.assertEqual(core_calls, list(comparison.JSON_SCENARIOS))
        self.assertEqual(set(result), set(core_calls))
        self.assertEqual(size, 2)


if __name__ == '__main__':
    unittest.main()
