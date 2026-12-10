"""Small real processes exercise readiness, isolation and failure cleanup."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
BENCHMARKS = ROOT / 'benchmarks'
sys.path.insert(0, str(BENCHMARKS))
import build_pipeline as pipeline

spec = importlib.util.spec_from_file_location('pipeline_comparison', BENCHMARKS / 'data-build-performance.py')
comparison = importlib.util.module_from_spec(spec)
spec.loader.exec_module(comparison)


CHILD = r'''
import json, os
from pathlib import Path
import subprocess, sys, time
sys.path.insert(0, sys.argv[1])
import build_pipeline as pipeline
root, name, mode = Path(sys.argv[2]), sys.argv[3], sys.argv[4]
work, result = root / name, root / (name + '.result.json')
(root / (name + '.pid')).write_text(str(os.getpid()))
if mode == 'fail-before':
    raise SystemExit(7)

def wait_for(path):
    deadline = time.monotonic() + 8
    while not path.exists():
        if time.monotonic() >= deadline:
            raise RuntimeError('test process never reached ' + str(path))
        time.sleep(.005)

with pipeline.child_channel() as channel:
    (work / 'public').mkdir(parents=True)
    cache = root / 'cache'
    if name == 'first':
        assert not cache.exists(), 'missing injection was not performed'
    else:
        assert cache.read_bytes() == b'recovered\n', 'corrupt did not use the repaired cache'
    cache.write_bytes(b'recovered')
    (work / 'public/data').write_bytes(b'private-' + name.encode())
    (root / (name + '.built')).write_text('sealed')
    if mode in ('hold', 'fail-after', 'bad-result'):
        worker = subprocess.Popen([sys.executable, '-c',
            'import os,signal,sys,time; from pathlib import Path; '
            'signal.signal(signal.SIGTERM,signal.SIG_IGN); '
            'Path(sys.argv[1]).write_text(str(os.getpid())); time.sleep(30)',
            str(root / (name + '.worker'))])
        wait_for(root / (name + '.worker'))
    data = {'key': 'same-cache', 'summary': 7}
    if mode.startswith('bad-') and mode != 'bad-result':
        message = {'schema': 1, 'token': channel.token, 'name': name,
                   'pid': os.getpid(), 'data': data}
        field = mode.removeprefix('bad-')
        if field in ('token', 'name'):
            message[field] = 'wrong'
        elif field == 'pid':
            message[field] += 1
        elif field == 'summary':
            message['data']['summary'] = 8
        raw = json.dumps(message).encode()
        if field == 'duplicate':
            raw = raw[:-1] + b',"data":{}}'
        elif field == 'oversize':
            raw = b'x' * (pipeline.MAX_READY_BYTES + 1)
        elif field == 'nonfinite':
            raw = raw[:-1] + b',"other":NaN}'
        elif field == 'empty':
            raw = b''
        if raw:
            os.write(channel.fd, raw)
        channel.close()
        time.sleep(30)
    else:
        channel.emit(data)
    if mode == 'hold':
        time.sleep(30)
    if name == 'first' and mode in ('normal', 'fail-after', 'bad-result'):
        wait_for(root / 'second.built')
        assert (work / 'public/data').read_bytes() == b'private-first'
    if mode == 'fail-after':
        raise SystemExit(9)
    if mode == 'no-result':
        raise SystemExit(0)
    result.write_text(json.dumps({'name': name, 'valid': mode != 'bad-result'}))
'''


@unittest.skipUnless(os.name == 'posix', 'owned process groups require POSIX')
class PipelineProcessTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.script = self.root / 'child.py'
        self.script.write_text(textwrap.dedent(CHILD))
        self.prepared = []

    def specs(self, first='normal', second='normal'):
        return [pipeline.BuildProcess(name, [sys.executable, str(self.script), str(BENCHMARKS),
                                             str(self.root), name, mode],
                                      self.root / (name + '.result.json'), self.root / name)
                for name, mode in (('first', first), ('second', second))]

    def prepare(self, name):
        self.prepared.append(name)
        cache = self.root / 'cache'
        if name == 'first':
            cache.write_bytes(b'seed')
            cache.unlink()
        else:
            self.assertEqual(cache.read_bytes(), b'recovered')
            self.assertEqual((self.root / 'first/public/data').read_bytes(), b'private-first')
            with cache.open('ab') as stream:
                stream.write(b'\n')

    def verify_ready(self, name, ready):
        self.assertIn(name, ('first', 'second'))
        if ready != {'key': 'same-cache', 'summary': 7}:
            raise ValueError('wrong readiness summary')

    def accept(self, name, result, _ready):
        self.assertEqual(result['name'], name)
        if not result['valid']:
            raise ValueError('independent audit rejected')
        return result

    def run_pair(self, first='normal', second='normal', **kwargs):
        return pipeline.run_pair(self.specs(first, second), prepare=self.prepare,
                                 verify_ready=self.verify_ready, accept=self.accept,
                                 timeout=kwargs.pop('timeout', 5), **kwargs)

    def assert_stopped(self):
        for path in [*self.root.glob('*.pid'), *self.root.glob('*.worker')]:
            pid = int(path.read_text())
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                try:
                    status = Path('/proc') / str(pid) / 'stat'
                    if status.exists() and status.read_text().split(') ', 1)[1].split()[0] == 'Z':
                        break  # Orphan reaping belongs to the OS; it is no longer running.
                    os.kill(pid, 0)
                except ProcessLookupError:
                    break
                time.sleep(.01)
            else:
                self.fail('pipeline left a running process: ' + str(pid))
        self.assertFalse(list(self.root.glob('*.result.json')))

    def test_real_pair_overlaps_private_audits_and_continues_the_same_recovered_cache(self):
        records, diagnostic = self.run_pair()
        self.assertEqual(self.prepared, ['first', 'second'])
        self.assertEqual(set(records), {'first', 'second'})
        self.assertEqual((self.root / 'cache').read_bytes(), b'recovered')
        rows = diagnostic['scenarios']
        self.assertLessEqual(rows['first']['ready_seconds'], rows['second']['started_seconds'])
        self.assertLess(rows['second']['started_seconds'], rows['first']['completed_seconds'])
        self.assertEqual((self.root / 'first/public/data').read_bytes(), b'private-first')
        self.assertEqual((self.root / 'second/public/data').read_bytes(), b'private-second')
        self.assert_stopped()

    def test_invalid_or_missing_current_process_message_never_launches_the_second_build(self):
        for mode in ('token', 'name', 'pid', 'summary', 'duplicate', 'oversize', 'nonfinite', 'empty'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as temporary:
                original = self.root
                self.root = Path(temporary)
                self.prepared = []
                try:
                    with self.assertRaises(ValueError):
                        self.run_pair('bad-' + mode)
                    self.assertEqual(self.prepared, ['first'])
                    self.assertFalse((self.root / 'second.pid').exists())
                    self.assert_stopped()
                finally:
                    self.root = original

    def test_failed_producer_before_ready_never_runs_the_next_fault(self):
        with self.assertRaises((ValueError, subprocess.CalledProcessError)):
            self.run_pair('fail-before')
        self.assertEqual(self.prepared, ['first'])
        self.assert_stopped()

    def test_failure_after_ready_stops_the_other_process_and_its_worker(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self.run_pair('fail-after', 'hold')
        self.assertEqual(self.prepared, ['first', 'second'])
        self.assert_stopped()

    def test_second_failure_stops_the_first_audit_and_its_worker(self):
        with self.assertRaises((ValueError, subprocess.CalledProcessError)):
            self.run_pair('hold', 'fail-before')
        self.assert_stopped()

    def test_final_audit_rejection_discards_all_partial_success_and_stops_workers(self):
        with self.assertRaisesRegex(ValueError, 'independent audit rejected'):
            self.run_pair('bad-result', 'hold')
        self.assert_stopped()

    def test_no_result_is_not_accepted_as_success(self):
        with self.assertRaisesRegex(ValueError, 'missing or oversized result'):
            self.run_pair('no-result')
        self.assert_stopped()

    def test_deadline_stops_both_process_groups_including_term_ignoring_workers(self):
        with self.assertRaises(TimeoutError):
            self.run_pair('hold', 'hold', timeout=.4)
        self.assert_stopped()

    def test_keyboard_interrupt_during_next_fault_stops_the_running_audit_tree(self):
        prepare = self.prepare
        def interrupt(name):
            if name == 'second':
                raise KeyboardInterrupt()
            prepare(name)
        with patch.object(self, 'prepare', side_effect=interrupt), self.assertRaises(KeyboardInterrupt):
            self.run_pair('hold')
        self.assert_stopped()

    def test_setup_exception_after_either_spawn_reaps_the_unregistered_process(self):
        original_root = self.root
        real_popen, real_set_blocking = pipeline.subprocess.Popen, pipeline.os.set_blocking
        for interrupted_spawn in (1, 2):
            with self.subTest(spawn=interrupted_spawn), tempfile.TemporaryDirectory() as temporary:
                self.root = Path(temporary)
                processes = []
                calls = 0
                def capture(*args, **kwargs):
                    process = real_popen(*args, **kwargs)
                    processes.append(process)
                    return process
                def interrupt(fd, blocking):
                    nonlocal calls
                    calls += 1
                    real_set_blocking(fd, blocking)
                    if calls == interrupted_spawn:
                        raise KeyboardInterrupt()
                try:
                    with patch.object(pipeline.subprocess, 'Popen', side_effect=capture), \
                            patch.object(pipeline.os, 'set_blocking', side_effect=interrupt), \
                            self.assertRaises(KeyboardInterrupt):
                        self.run_pair('hold', 'hold')
                    self.assertEqual(len(processes), interrupted_spawn)
                    self.assertTrue(all(process.poll() is not None for process in processes))
                    self.assert_stopped()
                finally:
                    self.root = original_root

    def test_pending_sigint_and_sigterm_during_registration_are_delivered_after_ownership(self):
        original_root = self.root
        real_popen, real_set_blocking = pipeline.subprocess.Popen, pipeline.os.set_blocking
        for sig in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(signal=sig), tempfile.TemporaryDirectory() as temporary:
                self.root = Path(temporary)
                processes = []
                def capture(*args, **kwargs):
                    process = real_popen(*args, **kwargs)
                    processes.append(process)
                    return process
                def interrupt(fd, blocking):
                    real_set_blocking(fd, blocking)
                    os.kill(os.getpid(), sig)
                try:
                    with patch.object(pipeline.subprocess, 'Popen', side_effect=capture), \
                            patch.object(pipeline.os, 'set_blocking', side_effect=interrupt), \
                            self.assertRaises(KeyboardInterrupt if sig == signal.SIGINT else SystemExit):
                        self.run_pair('hold')
                    self.assertEqual(len(processes), 1)
                    self.assertIsNotNone(processes[0].poll())
                    self.assert_stopped()
                finally:
                    self.root = original_root

    def test_deadline_is_rechecked_after_prepare_and_final_parent_verification(self):
        original_prepare = self.prepare
        def slow_prepare(name):
            original_prepare(name)
            time.sleep(.08)
        with patch.object(self, 'prepare', side_effect=slow_prepare), self.assertRaises(TimeoutError):
            self.run_pair(timeout=.04)
        self.assertFalse(list(self.root.glob('*.pid')))
        def slow_accept(_name, result, _ready):
            time.sleep(.35)
            return result
        with patch.object(self, 'accept', side_effect=slow_accept), self.assertRaises(TimeoutError):
            self.run_pair(timeout=.3)
        self.assert_stopped()

    def test_sigterm_of_the_coordinator_stops_its_child_sessions(self):
        coordinator = self.root / 'coordinator.py'
        coordinator.write_text(textwrap.dedent('''
            import json, sys
            from pathlib import Path
            sys.path.insert(0, sys.argv[1])
            import build_pipeline as pipeline
            root = Path(sys.argv[2])
            specs = [pipeline.BuildProcess(name, [sys.executable, sys.argv[3], sys.argv[1],
                     str(root), name, 'hold'], root / (name + '.result.json'), root / name)
                     for name in ('first', 'second')]
            def prepare(name):
                if name == 'second':
                    with (root / 'cache').open('ab') as stream: stream.write(b'\\n')
            pipeline.run_pair(specs, prepare=prepare, verify_ready=lambda *_: None,
                              accept=lambda _, result, __: result, timeout=10)
        '''))
        process = subprocess.Popen([sys.executable, str(coordinator), str(BENCHMARKS),
                                    str(self.root), str(self.script)])
        try:
            deadline = time.monotonic() + 5
            while not (self.root / 'second.worker').exists():
                if process.poll() is not None or time.monotonic() >= deadline:
                    self.fail('coordinator did not start both supervised processes')
                time.sleep(.01)
            process.send_signal(signal.SIGTERM)
            self.assertEqual(process.wait(timeout=5), 128 + signal.SIGTERM)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        self.assert_stopped()

    def test_stale_results_and_more_than_two_scenarios_are_rejected_before_preparation(self):
        specs = self.specs()
        specs[0].result.write_text('{"stale":true}')
        with self.assertRaisesRegex(ValueError, 'already exists'):
            self.run_pair()
        self.assertEqual(self.prepared, [])
        specs[0].result.unlink()
        with self.assertRaisesRegex(ValueError, 'exactly two'):
            pipeline.run_pair([*specs, specs[0]], prepare=self.prepare,
                              verify_ready=self.verify_ready, accept=self.accept)
        self.assertEqual(self.prepared, [])

    def test_protocol_rejects_overflowing_floats_as_well_as_nonfinite_constants(self):
        for raw in ('{"value":1e999}', '{"value":NaN}', '{"value":Infinity}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                pipeline.decode(raw)


class PipelineBindingTests(unittest.TestCase):
    def setUp(self):
        from tests.test_build_parallelism import StageHandoffTests
        self.fixture = StageHandoffTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        entries = self.fixture.candidate['public_manifest']['entries']
        patched = patch.object(comparison, 'ENTRIES', entries)
        patched.start()
        self.addCleanup(patched.stop)

    @staticmethod
    def diagnostic(pair):
        return {'schema': 1, 'mode': 'post-build-audit-overlap', 'pair_wall_seconds': 35,
                'scenarios': {pair[0]: {'pid': 123, 'started_seconds': 0,
                                      'ready_seconds': 4, 'completed_seconds': 30},
                              pair[1]: {'pid': 124, 'started_seconds': 5,
                                      'ready_seconds': 10, 'completed_seconds': 35}}}

    def test_pair_diagnostics_are_complete_equal_and_only_allowed_on_recovery_scenarios(self):
        for pair in comparison.PIPELINE_PAIRS:
            records = {name: copy.deepcopy(self.fixture.records[name]) for name in pair}
            trace = self.diagnostic(pair)
            for name in pair:
                records[name]['scenario_pipeline'] = copy.deepcopy(trace)
                comparison.verify_result(name, records[name], self.fixture.candidate, self.fixture.context)
            comparison.verify_pipeline_records(records)
            records[pair[1]]['scenario_pipeline']['pair_wall_seconds'] += 1
            with self.assertRaisesRegex(ValueError, 'diagnostics differ'):
                comparison.verify_pipeline_records(records)
            del records[pair[1]]['scenario_pipeline']
            with self.assertRaisesRegex(ValueError, 'missing from its paired'):
                comparison.verify_pipeline_records(records)
        bad = copy.deepcopy(self.fixture.records['candidate'])
        bad['scenario_pipeline'] = trace
        with self.assertRaisesRegex(ValueError, 'unexpected overlapped scenario'):
            comparison.verify_result('candidate', bad, self.fixture.candidate, self.fixture.context)

    def test_diagnostic_cannot_claim_next_build_before_ready_or_enter_evidence(self):
        pair = comparison.PIPELINE_PAIRS[1]
        trace = self.diagnostic(pair)
        trace['scenarios'][pair[1]]['started_seconds'] = 3
        with self.assertRaisesRegex(ValueError, 'before the previous sealed'):
            comparison.verify_pipeline_diagnostic(pair[0], trace, 30)
        with self.assertRaises(ValueError):
            comparison.no_evidence_timings({'scenario_pipeline': self.diagnostic(pair)})

    def test_final_result_cache_identity_and_summary_must_equal_ready(self):
        args = self.fixture.build_args('json-recovery')
        names = comparison.PIPELINE_PAIRS[1]
        result = copy.deepcopy(self.fixture.records[names[0]])
        ready = comparison.result_build_binding(result, self.fixture.context['candidate_producer'])
        def run_pair(_specs, *, prepare, verify_ready, accept):
            verify_ready(names[0], ready)
            for field, value in (('producer', '0' * 64), ('export_cache_key', '0' * 64),
                                 ('public_summary', {})):
                with self.subTest(ready_field=field), self.assertRaisesRegex(ValueError, 'readiness differs'):
                    verify_ready(names[0], {**ready, field: value})
            for field, value in (('export_cache_key', '0' * 64), ('public_summary', {}),
                                 ('layer_reuse', {}), ('export_cache_reuse', True)):
                changed = copy.deepcopy(result)
                changed[field] = value
                with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'final result differs'):
                    accept(names[0], changed, ready)
            changed = copy.deepcopy(result)
            changed['evidence']['public_manifest']['version'] = 'changed'
            with self.assertRaisesRegex(ValueError, 'final result differs'):
                accept(names[0], changed, ready)
            raise RuntimeError('binding probes complete')
        with patch.object(comparison.build_pipeline, 'run_pair', side_effect=run_pair), \
                self.assertRaisesRegex(RuntimeError, 'binding probes complete'):
            comparison.overlapped_builds(args, names, args.work / 'layers',
                                         self.fixture.candidate, self.fixture.context, lambda _: None,
                                         cores=args.work / 'cores', expected_key=self.fixture.cache_key)

    def test_overlapped_json_branch_injects_corruption_into_the_missing_builds_recovered_cache(self):
        args = self.fixture.build_args('json-recovery')
        names = comparison.PIPELINE_PAIRS[1]
        cores = args.work / 'cores'
        self.fixture.populate_core(cores)
        target = sorted((cores / self.fixture.cache_key / 'entries').glob('*.json'))[0]
        original = target.read_bytes()
        calls = []
        def run_pair(specs, *, prepare, verify_ready, accept):
            records = {}
            for spec in specs:
                prepare(spec.name)
                calls.append(spec.name)
                if spec.name == 'json-missing':
                    self.assertFalse(target.exists())
                else:
                    self.assertEqual(target.read_bytes(), original + b'\n')
                    self.assertTrue(specs[0].work.is_dir())
                target.write_bytes(original)
                spec.work.mkdir()
                result = copy.deepcopy(self.fixture.records[spec.name])
                ready = comparison.result_build_binding(result, self.fixture.context['candidate_producer'])
                verify_ready(spec.name, ready)
                records[spec.name] = accept(spec.name, result, ready)
            return records, self.diagnostic(names)
        with patch.object(comparison.build_pipeline, 'run_pair', side_effect=run_pair):
            records, size = comparison.json_builds(args, args.work / 'layers', self.fixture.candidate,
                                                    self.fixture.context, names, cores=cores,
                                                    expected_key=self.fixture.cache_key, overlap=True)
        self.assertEqual(calls, list(names))
        self.assertEqual(target.read_bytes(), original)
        self.assertEqual(size, self.fixture.cache_bytes)
        self.assertFalse(any((args.work / name).exists() for name in names))
        self.assertEqual(records[names[0]]['scenario_pipeline'], records[names[1]]['scenario_pipeline'])

    def test_complete_result_verifier_still_rejects_failed_independent_evidence_after_ready(self):
        args = self.fixture.build_args('db-cache')
        names = comparison.PIPELINE_PAIRS[0]
        result = copy.deepcopy(self.fixture.records[names[0]])
        ready = comparison.result_build_binding(result, self.fixture.context['candidate_producer'])
        def run_pair(_specs, *, prepare, verify_ready, accept):
            verify_ready(names[0], ready)
            del result['audit_seconds']['japanese_catalog']
            accept(names[0], result, ready)
        with patch.object(comparison.build_pipeline, 'run_pair', side_effect=run_pair), \
                self.assertRaisesRegex(ValueError, 'incomplete independent audit'):
            comparison.overlapped_builds(args, names, args.work / 'layers', self.fixture.candidate,
                                         self.fixture.context, lambda _: None)

    def test_cli_opt_in_rejects_all_and_unrelated_stages_and_helper_is_code_bound(self):
        for stage in ('all', 'cold', 'db-seed', 'seed', 'json-seed', 'json-warm', 'assemble'):
            with self.subTest(stage=stage), patch.object(sys, 'argv',
                    ['benchmark', '--stage', stage, '--overlap-cache-audits']), \
                    patch('sys.stderr'), self.assertRaises(SystemExit) as raised:
                comparison.main()
            self.assertEqual(raised.exception.code, 2)
        identity = comparison.code_identity(self.fixture.repo)
        self.assertEqual(identity['benchmarks']['build_pipeline.py'],
                         comparison.file_info(BENCHMARKS / 'build_pipeline.py'))


class PipelineReadyBoundaryTests(unittest.TestCase):
    def test_ready_is_emitted_only_after_producer_return_and_before_public_audits(self):
        from scripts import production_build
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            repo = root / 'repo'
            (repo / 'scripts').mkdir(parents=True)
            (repo / 'scripts/production_build.py').write_text('# identify production entrypoint')
            report = {'export_cache_key': None, 'export_cache_reuse': False, 'layer_reuse': {},
                      'summary': {'sealed': True}, 'manifest': {'version': 'test'}}
            events = []
            ready = Mock()
            ready.emit.side_effect = lambda _value: events.append('ready')
            def build(_source, _tomoshi, _work, output, _producer, **_kwargs):
                self.assertEqual(ready.emit.call_count, 0)
                output.mkdir()
                (output / 'catalog-integrity.json').write_text('{"files":{}}')
                events.append('producer-return')
                return report
            def audit(*_args):
                self.assertEqual(events, ['producer-return', 'ready'])
                raise RuntimeError('stop after boundary')
            with patch.object(production_build, 'build', side_effect=build), \
                    patch.object(comparison, 'audit_paged_catalog', side_effect=audit), \
                    self.assertRaisesRegex(RuntimeError, 'stop after boundary'):
                comparison._single(repo, root, root, root / 'work', 'producer', None,
                                   comparison.CURRENT, {}, ready=ready)
            ready.emit.assert_called_once_with(comparison.sealed_build_binding(report, 'producer'))
            ready.reset_mock()
            with patch.object(production_build, 'build', side_effect=ValueError('seal or cache save failed')), \
                    self.assertRaisesRegex(ValueError, 'seal or cache save failed'):
                comparison._single(repo, root, root, root / 'failed', 'producer', None,
                                   comparison.CURRENT, {}, ready=ready)
            ready.emit.assert_not_called()


if __name__ == '__main__':
    unittest.main()
