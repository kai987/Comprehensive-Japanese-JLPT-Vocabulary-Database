import hashlib
import copy
from pathlib import Path
import re
import shlex
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from ci import frozen_artifacts as fixtures
from ci.build_summary import render


class FrozenArtifactsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_asset_identity_checks_bytes_hash_and_symlink(self):
        data = self.root / 'source.gz'
        data.write_bytes(b'original')
        expected = {'bytes': 8, 'sha256': hashlib.sha256(b'original').hexdigest()}
        self.assertTrue(fixtures.verified(data, expected))
        data.write_bytes(b'modified')
        self.assertFalse(fixtures.verified(data, expected))
        data.write_bytes(b'original!')
        self.assertFalse(fixtures.verified(data, expected))
        link = self.root / 'link.gz'
        link.symlink_to(data)
        self.assertFalse(fixtures.verified(link, expected))

    def test_zip_rejects_extra_duplicate_link_and_oversized_members_before_writes(self):
        cases = [('extra', [('file.json', b'{}'), ('extra.json', b'{}')], 100),
                 ('duplicate', [('file.json', b'{}'), ('file.json', b'{}')], 100),
                 ('oversize', [('file.json', b'123456')], 5),
                 ('traversal', [('../file.json', b'{}')], 100)]
        for name, entries, budget in cases:
            archive = self.root / (name + '.zip')
            with zipfile.ZipFile(archive, 'w') as stream:
                for path, content in entries:
                    stream.writestr(path, content)
            out = self.root / name
            with self.assertRaises(ValueError):
                fixtures.extract_zip(archive, out, {'file.json'}, budget)
            self.assertFalse(out.exists())
        archive = self.root / 'link.zip'
        with zipfile.ZipFile(archive, 'w') as stream:
            member = zipfile.ZipInfo('file.json')
            member.create_system = 3
            member.external_attr = 0o120777 << 16
            stream.writestr(member, '/tmp/target')
        with self.assertRaises(ValueError):
            fixtures.extract_zip(archive, self.root / 'link-out', {'file.json'}, 100)

    def test_local_exact_asset_needs_no_network_and_wrong_bytes_never_replace_it(self):
        source = self.root / 'source'
        source.write_bytes(b'fixture')
        spec = {'assets': {'test': {'name': 'fixture.gz', 'bytes': 7,
                                  'sha256': hashlib.sha256(b'fixture').hexdigest()}}}
        with patch.object(fixtures, 'SPEC', spec), patch.object(fixtures.subprocess, 'run') as network:
            out = fixtures.asset('test', self.root / 'assets', local=source)
            self.assertEqual(out.read_bytes(), b'fixture')
            source.write_bytes(b'corrupt')
            self.assertEqual(fixtures.asset('test', out.parent, local=source).read_bytes(), b'fixture')
            network.assert_not_called()

    def test_summary_stays_small_with_large_audit_and_reports_failure_truthfully(self):
        report = {'equivalent': True, 'source_sha256': 'a' * 64,
                  'matching_verification': {'count': 1869, 'changes': [{'large': 'x' * 2000}] * 5000},
                  'correction_verification': {'statuses': {'applied': 379}, 'applied_keys': list(range(100000))}}
        summary = render(report)
        self.assertIn('PASS', summary)
        self.assertIn('1869', summary)
        self.assertIn('379', summary)
        self.assertLess(len(summary.encode()), 4096)
        report['equivalent'] = False
        self.assertIn('FAIL', render(report))
        self.assertNotIn('PASS', render(report))

    def test_summary_keeps_database_and_json_cache_scenarios_distinct(self):
        result = {'phase_seconds': {'cold_build_total': 12, 'seal': 3},
                  'exact_evidence_matches_uncached': True}
        report = {'equivalent': True,
                  'layer_cache_scenarios': {'seed': result, 'warm': result, 'partial': result},
                  'export_cache_scenarios': {name: result for name in ('seed', 'warm', 'missing', 'corrupt')},
                  'paging_verification': {'combinations': 5184, 'indexed_rows': 1003709,
                                          'file_count': 1427, 'files': ['large-proof'] * 10000}}
        summary = render(report)
        for name in ('seed', 'warm', 'partial'):
            self.assertIn('| DB cache / ' + name + ' |', summary)
        for name in ('seed', 'warm', 'missing', 'corrupt'):
            self.assertIn('| JSON cache / ' + name + ' |', summary)
        self.assertIn('exact evidence equal', summary)
        self.assertIn('5184', summary)
        self.assertLess(len(summary.encode()), 4096)
        report['export_cache_scenarios']['corrupt'] = {'phase_seconds': {}}
        self.assertIn('incomplete — inspect evidence', render(report))

    def test_summary_separates_nine_build_phase_totals_from_validation_wall_time(self):
        baseline = {'phase_seconds': {'cold_build_total': 12, 'seal': 3},
                    'subprocess_wall_seconds': 20,
                    'audit_seconds': {'source_verification': 0.5, 'db_master_integrity_fingerprint': 1}}
        candidate = {'phase_seconds': {'cold_build_total': 10, 'seal': 2},
                     'subprocess_wall_seconds': 30,
                     'audit_seconds': {'source_verification': 0.5, 'db_master_integrity_fingerprint': 1,
                                       'japanese_catalog': 4, 'japanese_learning': 2,
                                       'pitch_accent': 3, 'catalog_cache_checks': 1.5},
                     'exact_evidence_matches_uncached': True}
        report = {'equivalent': True, 'runs': {'baseline': baseline, 'candidate': candidate},
                  'layer_cache_scenarios': {name: candidate for name in ('seed', 'warm', 'partial')},
                  'export_cache_scenarios': {name: candidate for name in ('seed', 'warm', 'missing', 'corrupt')}}
        original = copy.deepcopy(report)
        summary = render(report)
        self.assertIn('| cold_build_total (s) | Wall incl. verification (s) | Audits (s) |', summary)
        self.assertIn('| baseline | 12 | 20 | 1.5 |', summary)
        self.assertIn('| candidate | 10 | 30 | 12.0 |', summary)
        self.assertIn('| **All 9 builds** | **92** | **260** | **97.5** |', summary)
        self.assertIn('| Master DB integrity + fingerprint | 9 | 9 |', summary)
        self.assertIn('| Japanese catalog | 32 | 8 |', summary)
        self.assertIn('| Japanese learning examples | 16 | 8 |', summary)
        self.assertIn('| Pitch accent | 24 | 8 |', summary)
        self.assertIn('| Repeated catalog checks (3 per candidate run) | 12.0 | 8 |', summary)
        self.assertEqual(report, original)

    def test_summary_keeps_missing_old_timings_unknown_instead_of_zero_or_partial_totals(self):
        report = {'equivalent': True, 'runs': {
            'baseline': {'phase_seconds': {'cold_build_total': 12, 'seal': 3}},
            'candidate': {'phase_seconds': {'cold_build_total': 10, 'seal': 2},
                          'subprocess_wall_seconds': 30, 'audit_seconds': {'paged_catalog': 3}}}}
        summary = render(report)
        self.assertIn('| baseline | 12 | — | — | — | 3 |', summary)
        self.assertIn('| **All 2 builds** | **22** | **—** | **—** |', summary)
        self.assertIn('| Paging | 3 | 1 |', summary)
        self.assertIn('Older reports without these measurements show —', summary)

    def test_parallel_summary_uses_disjoint_wall_and_labels_cross_job_totals(self):
        result = {'phase_seconds': {'cold_build_total': 10}, 'subprocess_wall_seconds': 20,
                  'audit_seconds': {'source_verification': 1, 'japanese_catalog': 7,
                                    'japanese_learning': 3, 'pitch_accent': 2},
                  'audit_wall_seconds': 8.5}
        report = {'equivalent': True, 'runs': {'candidate': result},
                  'execution': {'topology': 'independent-cache-jobs'}}
        summary = render(report)
        self.assertIn('| candidate | 10 | 20 | 8.5 |', summary)
        self.assertNotIn('| candidate | 10 | 20 | 13 |', summary)
        self.assertIn('cumulative work across jobs and any overlapping scenarios, not workflow elapsed time', summary)
        self.assertIn('No cross-runner cache speedup percentages', summary)
        self.assertIn('can overlap within an audit group', summary)

    def test_early_json_summary_keeps_pending_acceptance_recovery_order_and_quality_cost_distinct(self):
        report = {'equivalent': True, 'execution': {'topology': 'early-json-seed'}}
        summary = render(report)
        self.assertIn('cold builds ran sequentially on the same runner', summary)
        self.assertIn('DB seed ran on a separate runner', summary)
        self.assertIn('pending JSON seed', summary)
        self.assertIn('strict cold reference', summary)
        self.assertIn('exact pending-proof acceptance', summary)
        self.assertIn('branch with ordered missing → corrupt repairs', summary)
        self.assertIn('two consecutive repairs on the same writable cache', summary)
        self.assertIn('mandatory final gates', summary)
        self.assertIn('outside these nine build measurements', summary)
        self.assertIn('cumulative work across jobs and any overlapping scenarios, not workflow elapsed time', summary)

    def test_pipeline_elapsed_is_displayed_once_and_not_added_to_cumulative_work(self):
        pipeline = {'schema': 1, 'mode': 'post-build-audit-overlap',
                    'pair_wall_seconds': 30,
                    'scenarios': {'json-missing': {'started_seconds': 0, 'ready_seconds': 10,
                                                   'completed_seconds': 20, 'pid': 101},
                                  'json-corrupt': {'started_seconds': 10, 'ready_seconds': 20,
                                                   'completed_seconds': 30, 'pid': 102}}}
        result = {'phase_seconds': {'cold_build_total': 10}, 'subprocess_wall_seconds': 20,
                  'audit_seconds': {'japanese_catalog': 8}, 'audit_wall_seconds': 8,
                  'scenario_pipeline': pipeline, 'exact_evidence_matches_uncached': True}
        report = {'equivalent': True, 'execution': {'topology': 'early-json-seed'},
                  'export_cache_scenarios': {'missing': copy.deepcopy(result), 'corrupt': copy.deepcopy(result)}}
        original = copy.deepcopy(report)
        summary = render(report)
        self.assertEqual(summary.count('| json-missing → json-corrupt | 30 |'), 1)
        self.assertIn('| **All 2 builds** | **20** | **40** | **16** |', summary)
        self.assertIn('Both complete audited results remain required', summary)
        self.assertIn('not an additional duration', summary)
        self.assertEqual(report, original)
        report['export_cache_scenarios']['corrupt']['scenario_pipeline']['pair_wall_seconds'] = 31
        with self.assertRaisesRegex(ValueError, 'differs between paired scenarios'):
            render(report)

    def test_japanese_subphase_diagnostics_do_not_inflate_audit_or_build_totals(self):
        result = {'phase_seconds': {'cold_build_total': 10}, 'subprocess_wall_seconds': 20,
                  'audit_seconds': {'japanese_catalog': 7}, 'audit_wall_seconds': 7.5,
                  'audit_profiles': {'japanese_catalog': {
                      'total_seconds': 6.8,
                      'phases_seconds': {'structural_validation': 2.3, 'core_reconstruction': 4.5}}}}
        report = {'equivalent': True, 'runs': {'candidate': result}}
        original = copy.deepcopy(report)
        summary = render(report)
        self.assertIn('| candidate | 10 | 20 | 7.5 |', summary)
        self.assertIn('| **All 1 builds** | **10** | **20** | **7.5** |', summary)
        self.assertIn('| structural_validation | 2.3 | 1 |', summary)
        self.assertIn('already included in Japanese catalog elapsed time', summary)
        self.assertIn('not additional wall time or content proof', summary)
        self.assertEqual(report, original)


class WorkflowArtifactContractsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = (Path(__file__).resolve().parents[1]
                  / '.github/workflows/data-build-performance.yml').read_text()
        boundaries = list(re.finditer(r'^  ([a-z][a-z0-9-]*):\n', source, re.MULTILINE))
        cls.jobs = {match[1]: source[match.end():boundaries[index + 1].start()
                                    if index + 1 < len(boundaries) else len(source)]
                    for index, match in enumerate(boundaries)}

    def needs(self, name):
        value = re.search(r'^    needs: (.+)$', self.jobs[name], re.MULTILINE).group(1)
        return [part.strip() for part in value.removeprefix('[').removesuffix(']').split(',')]

    def benchmark_commands(self, name):
        commands = [line.strip() for line in self.jobs[name].splitlines()
                    if line.strip().startswith('python benchmarks/data-build-performance.py ')]
        result = []
        for command in commands:
            arguments = shlex.split(command)[2:]
            flags = {}
            for flag in ('--overlap-cache-audits', '${overlap_args[@]}'):
                self.assertLessEqual(arguments.count(flag), 1)
                if flag in arguments:
                    arguments.remove(flag)
                    flags[flag] = True
            self.assertEqual(len(arguments) % 2, 0)
            pairs = list(zip(arguments[::2], arguments[1::2]))
            self.assertEqual(len({key for key, _ in pairs}), len(pairs))
            result.append({**dict(pairs), **flags})
        return result

    def benchmark_options(self, name, stage=None):
        commands = self.benchmark_commands(name)
        if stage is not None:
            commands = [command for command in commands if command['--stage'] == stage]
        self.assertEqual(len(commands), 1)
        return commands[0]

    def test_seed_batches_original_builds_before_strict_join_with_private_workspaces(self):
        self.assertEqual(self.needs('seed'), ['route'])
        job = self.jobs['seed']
        commands = self.benchmark_commands('seed')
        self.assertEqual([command['--stage'] for command in commands], ['db-seed', 'json-seed', 'seed'])
        self.assertTrue(all(command['--audit-workers'] == '2' for command in commands))
        self.assertEqual(job.count('uses: ./.github/actions/verified-build-inputs'), 1)
        self.assertNotIn('uses: actions/download-artifact', job)
        database, json_seed, joined = commands
        self.assertNotEqual(database['--work'], json_seed['--work'])
        self.assertEqual(database['--state-dir'], json_seed['--db-state-dir'])
        self.assertEqual(database['--output'], json_seed['--db-seed-result'])
        self.assertEqual(database['--output'], joined['--db-seed-result'])
        self.assertNotEqual(database['--state-dir'], joined['--state-dir'])
        self.assertNotEqual(json_seed['--output'], database['--output'])
        self.assertIn('db_seed_sha256: ${{ steps.db_state.outputs.sha256 }}', job)
        self.assertIn('result_sha256: ${{ steps.json_state.outputs.result_sha256 }}', job)
        self.assertIn('snapshot_sha256: ${{ steps.json_state.outputs.snapshot_sha256 }}', job)
        self.assertIn('state_sha256: ${{ steps.state.outputs.sha256 }}', job)

    def test_json_seed_reads_exact_pending_db_result_without_waiting_for_cold_reference(self):
        job = self.jobs['seed']
        self.assertIn('name: ci-db-seed-result-${{ github.run_id }}-${{ github.run_attempt }}', job)
        self.assertIn('DB_SEED_SHA256: ${{ steps.db_state.outputs.sha256 }}', job)
        self.assertNotIn('needs.seed.', job)
        options = self.benchmark_options('seed', 'json-seed')
        self.assertEqual(options['--stage'], 'json-seed')
        self.assertEqual(options['--db-seed-result'], '$RUNNER_TEMP/db-seed-report/db-seed.json')
        self.assertEqual(options['--db-seed-result-sha256'], '$DB_SEED_SHA256')
        self.assertEqual(options['--db-state-dir'], '$RUNNER_TEMP/db-state')
        self.assertEqual(options['--json-state-dir'], '$RUNNER_TEMP/json-state')
        self.assertNotIn('--state-dir', options)
        self.assertNotIn('--state-sha256', options)

    def test_combined_seed_requires_current_run_cold_proof_before_publication(self):
        job = self.jobs['seed']
        waiter = next(line.strip() for line in job.splitlines()
                      if line.strip().startswith('python ci/wait_run_artifact.py '))
        arguments = shlex.split(waiter)
        for key, value in (('--repository', '$GITHUB_REPOSITORY'), ('--run-id', '$GITHUB_RUN_ID'),
                           ('--attempt', '$GITHUB_RUN_ATTEMPT'), ('--producer-job', 'cold'),
                           ('--name', 'ci-cold-result-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT'),
                           ('--output', '$RUNNER_TEMP/cold-result'), ('--members', 'cold.json'),
                           ('--timeout-seconds', '600'), ('--github-output', '$GITHUB_OUTPUT')):
            self.assertEqual(arguments[arguments.index(key) + 1], value)
        self.assertIn('COLD_SHA256: ${{ steps.cold_result.outputs.cold_sha256 }}', job)
        options = self.benchmark_options('seed', 'seed')
        self.assertEqual(options['--cold-result'], '$RUNNER_TEMP/cold-result/cold.json')
        self.assertEqual(options['--cold-result-sha256'], '$COLD_SHA256')
        self.assertEqual(options['--db-seed-result-sha256'], '$DB_SEED_SHA256')
        self.assertLess(job.index('--stage json-seed'), job.index('python ci/wait_run_artifact.py '))
        self.assertLess(job.index('python ci/wait_run_artifact.py '), job.index('--stage seed '))
        self.assertLess(job.index('--stage seed '), job.index('uses: actions/upload-artifact'))
        for name in ('ci-db-seed-state', 'ci-db-seed-result', 'ci-json-seed-state',
                     'ci-result-json-seed', 'ci-json-snapshot', 'ci-seed-reference'):
            self.assertEqual(job.count('name: ' + name + '-${{ github.run_id }}-${{ github.run_attempt }}'), 1)

    def test_json_consumers_still_wait_for_strict_reference_and_exact_pending_snapshot(self):
        self.assertEqual(self.needs('json-cache'), ['route', 'seed'])
        job = self.jobs['json-cache']
        self.assertIn('stage: [json-warm, json-recovery]', job)
        self.assertIn('STATE_SHA256: ${{ needs.seed.outputs.state_sha256 }}', job)
        self.assertIn('JSON_SEED_SHA256: ${{ needs.seed.outputs.result_sha256 }}', job)
        self.assertIn('JSON_SNAPSHOT_SHA256: ${{ needs.seed.outputs.snapshot_sha256 }}', job)
        options = self.benchmark_options('json-cache')
        self.assertEqual(options['--state-dir'], '$RUNNER_TEMP/reference')
        self.assertEqual(options['--state-sha256'], '$STATE_SHA256')
        self.assertEqual(options['--json-seed-result-sha256'], '$JSON_SEED_SHA256')
        self.assertEqual(options['--json-snapshot-sha256'], '$JSON_SNAPSHOT_SHA256')
        self.assertEqual(options['--json-snapshot'], '$RUNNER_TEMP/json-state/snapshot.json')

    def test_pending_success_cannot_skip_assembly_or_full_publication_gates(self):
        expected = {'route', 'cold', 'seed', 'quality', 'db-cache',
                    'json-cache', 'assemble', 'browser', 'full-source'}
        self.assertEqual(set(self.jobs), expected)
        self.assertEqual(self.needs('assemble'), ['route', 'seed', 'db-cache', 'json-cache'])
        self.assertEqual(set(self.needs('full-source')), expected - {'full-source'})
        gate = self.jobs['full-source']
        self.assertIn('passed = workflow_gate(needs)', gate)
        self.assertIn("if: success() && needs.route.outputs.full == 'true'", gate)
        self.assertIn("if: success() && steps.publish.outputs.eligible == 'true'", gate)
        for name, job in self.jobs.items():
            with self.subTest(job=name):
                self.assertNotRegex(job, r'(?m)^    continue-on-error:')
                if name != 'route':
                    self.assertNotIn('continue-on-error:', job)

    def test_audit_overlap_is_enabled_only_for_two_continuous_cache_recovery_pairs(self):
        self.assertTrue(self.benchmark_options('db-cache')['--overlap-cache-audits'])
        self.assertTrue(self.benchmark_options('json-cache')['${overlap_args[@]}'])
        job = self.jobs['json-cache']
        self.assertIn('overlap_args=()', job)
        self.assertIn('if [[ "$STAGE" == json-recovery ]]; then\n'
                      '            overlap_args+=(--overlap-cache-audits)\n'
                      '          fi', job)
        for name in ('cold', 'seed', 'assemble'):
            for command in self.benchmark_commands(name):
                self.assertNotIn('--overlap-cache-audits', command)
                self.assertNotIn('${overlap_args[@]}', command)


if __name__ == '__main__':
    unittest.main()
