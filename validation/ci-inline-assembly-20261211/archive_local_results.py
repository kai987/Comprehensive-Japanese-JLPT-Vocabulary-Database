"""Archive completed local trials without repeating their full proofs.

This is a compressed evidence summary, not an original full-proof archive or a
hosted-CI acceptance. It never starts a build, waits for missing results, scans
directories, follows private/work paths, or removes the original local files.
The explicit --screen-only mode retains the first AB pair without evaluating or
relaxing the separate three-pair full gate.
"""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import math
from pathlib import Path, PurePosixPath
import re
import statistics
import sys


sys.dont_write_bytecode = True
GROUPS = (
    ('json-screen-ab', 'json-recovery', ('serial', 'overlap')),
    ('json-confirm-ba', 'json-recovery', ('overlap', 'serial')),
    ('db-screen-ab', 'db-cache', ('serial', 'overlap')),
)
SCENARIOS = {'json-recovery': ('json-missing', 'json-corrupt'),
             'db-cache': ('db-warm', 'db-partial')}
BASELINE_COMMIT = '943b16d5baf342704b1cd9aa3627f82f2d770bde'
SEED_RECEIPT_SHA256 = '149808dc41ac3790a82a3979462eb3e147fd0c74c561e50bb7d97f5734ee6098'
SEED_EVIDENCE_SHA256 = '56e956dc1eb5f53cc199da2edc215cebafdf8b970dae19491c7c4fd39fe5b4d3'
CPU_FIELDS = {'self_user_seconds', 'self_system_seconds',
              'children_user_seconds', 'children_system_seconds'}
MAX_INPUT_BYTES = 64 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def raw_proof(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def canonical_proof(value):
    return raw_proof(canonical(value))


def exact(left, right):
    return canonical(left) == canonical(right)


def finite(value, label, *, positive=False):
    require(type(value) in (int, float) and math.isfinite(value)
            and (value > 0 if positive else value >= 0), 'invalid numeric field: ' + label)
    return value


def close(left, right, label):
    require(type(left) in (int, float) and math.isfinite(left)
            and math.isclose(left, right, rel_tol=1e-12, abs_tol=1e-9),
            'recomputed measurement differs: ' + label)


def decode(raw):
    def unique(pairs):
        value = {}
        for key, child in pairs:
            require(key not in value, 'duplicate JSON key: ' + key)
            value[key] = child
        return value
    def floating(value):
        result = float(value)
        require(math.isfinite(result), 'non-finite JSON number')
        return result
    def invalid(value):
        raise ValueError('non-finite JSON constant: ' + value)
    return json.loads(raw, object_pairs_hook=unique, parse_float=floating, parse_constant=invalid)


def regular_bytes(path):
    require(path.is_file() and not path.is_symlink(), 'missing regular input: ' + str(path))
    require(path.stat().st_size <= MAX_INPUT_BYTES, 'input exceeds explicit size bound: ' + str(path))
    return path.read_bytes()


class Inputs:
    """Only fixed relative file names are opened; there is no directory walk."""
    def __init__(self, root):
        self.root = root.resolve()
        self.files = {}

    def path(self, relative):
        name = PurePosixPath(relative)
        require(relative and name.as_posix() == relative and not name.is_absolute()
                and not ({'', '.', '..', 'private', 'work'} & set(relative.split('/')))
                and '\\' not in relative, 'unsafe or private/work input path: ' + relative)
        path = self.root / name
        resolved = path.resolve()
        require(resolved.is_relative_to(self.root)
                and not ({'private', 'work'} & set(resolved.relative_to(self.root).parts)),
                'input resolves into private/work or outside the measurements root')
        return path

    def raw(self, relative):
        raw = regular_bytes(self.path(relative))
        proof = raw_proof(raw)
        require(relative not in self.files or exact(self.files[relative], proof),
                'input changed while archiving: ' + relative)
        self.files[relative] = proof
        return raw

    def json(self, relative):
        return decode(self.raw(relative))

    def jsonl(self, relative):
        return [decode(line) for line in self.raw(relative).splitlines() if line.strip()]

    def attachment(self, relative, document):
        return {'path': relative, 'file': self.files[relative], 'document': document}

    def reference(self, relative):
        if relative not in self.files:
            self.raw(relative)
        return {'path': relative, 'file': self.files[relative]}

    def unchanged(self):
        for relative, proof in self.files.items():
            require(exact(raw_proof(regular_bytes(self.path(relative))), proof),
                    'input changed before final archive write: ' + relative)


def validator(repo):
    repo = repo.resolve()
    path = repo / 'benchmarks/data-build-performance.py'
    proof = raw_proof(regular_bytes(path))
    sys.path[:0] = [str(repo), str(repo / 'benchmarks')]
    spec = importlib.util.spec_from_file_location('local_archive_build_checks', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, {'path': str(path), 'file': proof}


def complete_inputs(inputs, groups):
    # The comparison is written only after both successful workers/controllers.
    # Refuse an unfinished collection before opening any full result/proof file.
    comparisons = {}
    for label, _stage, order in groups:
        comparisons[label] = inputs.json(f'trials/{label}/comparison.json')
        for position, variant in enumerate(order, 1):
            cleanup = inputs.json(f'trials/{label}/{position}-{variant}/cleanup.json')
            require(cleanup.get('private_state_removed') is True
                    and cleanup.get('empty_work_removed') is True,
                    'trial is not completely cleaned up: ' + label + '/' + variant)
            inputs.json(f'{label}-{position}-{variant}-controller.json')
    return comparisons


def read_seed(inputs, checks):
    prefix = 'seed/receipts/'
    pointer = inputs.json('seed-receipt-sha.json')
    seed = inputs.json(prefix + 'seed.json')
    seed_file = inputs.files[prefix + 'seed.json']
    require(exact(seed_file, pointer) and seed_file['sha256'] == SEED_RECEIPT_SHA256,
            'seed receipt differs from the genuine prepared local seed')
    require(type(seed.get('schema')) is int and seed['schema'] == 1
            and seed['kind'] == 'controlled-local-json-seed'
            and seed['publication_eligible'] is False and seed['baseline_commit'] == BASELINE_COMMIT,
            'invalid local-only seed identity')
    proof = inputs.json(prefix + 'local-candidate-proof.json')
    result = inputs.json(prefix + 'seed-result.json')
    preflight = inputs.json(prefix + 'preflight.json')
    published = inputs.json(prefix + 'published-body-comparison.json')
    for name, field in (('local-candidate-proof.json', 'local_candidate_file'),
                        ('seed-result.json', 'seed_result_file'),
                        ('published-body-comparison.json', 'published_body_comparison_file')):
        require(exact(inputs.files[prefix + name], seed[field]), 'seed file digest differs: ' + name)
    proof_bytes = canonical(proof)
    identity = raw_proof(proof_bytes)
    require(identity['sha256'] == seed['local_candidate_evidence_sha256'] == SEED_EVIDENCE_SHA256
            and canonical(result['evidence']) == proof_bytes, 'complete seed proof differs')
    require(exact(preflight['context'], seed['context'])
            and exact(preflight['source_files'], seed['source_files'])
            and exact(preflight['db_cache_files'], seed['db_files']), 'seed preflight binding differs')
    require(published['local_complete_evidence_sha256'] == identity['sha256']
            and isinstance(published['checks'], dict) and published['checks']
            and all(value is True for value in published['checks'].values()),
            'recorded local/hosted body comparison did not pass')
    checks.verify_result('json-seed', result, None, seed['context'], compare_candidate=False)
    evidence_pointer = {
        'kind': 'canonical-evidence-reference', 'canonical': identity,
        'canonical_encoding': 'UTF-8 JSON; ensure_ascii=false; sort_keys=true; separators=(comma,colon); allow_nan=false',
        'source_file': inputs.reference(prefix + 'local-candidate-proof.json'),
        'bound_by_seed_receipt': inputs.reference(prefix + 'seed.json'),
        'full_proof_included': False,
    }
    compact_result = {**result, 'evidence': copy.deepcopy(evidence_pointer)}
    controller_name = 'seed-preparation-controller.json'
    controller = inputs.json(controller_name)
    seed_archive = {
        'receipt_pointer': inputs.attachment('seed-receipt-sha.json', pointer),
        'receipt': inputs.attachment(prefix + 'seed.json', seed),
        'preflight': inputs.attachment(prefix + 'preflight.json', preflight),
        'seed_result': inputs.attachment(prefix + 'seed-result.json', compact_result),
        'complete_evidence': evidence_pointer,
        'published_body_comparison': inputs.attachment(prefix + 'published-body-comparison.json', published),
        'preparation_controller': inputs.attachment(controller_name, controller),
        'preparation_log': inputs.reference('seed-preparation.log'),
    }
    return seed, proof, proof_bytes, evidence_pointer, seed_archive


def read_driver(inputs):
    driver = inputs.reference('recovery_screen.py')
    events = inputs.jsonl('driver-preparation.log')
    require(events, 'missing original/current driver revision record')
    previous = events[0].get('previous_sha256')
    require(isinstance(previous, str) and re.fullmatch('[a-f0-9]{64}', previous),
            'invalid original driver SHA')
    original = previous
    for event in events:
        require(event.get('measurement_started') is False
                and event.get('previous_sha256') == previous
                and isinstance(event.get('sha256'), str) and re.fullmatch('[a-f0-9]{64}', event['sha256']),
                'driver revision history changed after measurement or lost its chain')
        previous = event['sha256']
    require(previous == driver['file']['sha256'] and events[-1]['bytes'] == driver['file']['bytes'],
            'current driver differs from its frozen preparation record')
    probe = inputs.json('cancellation-probe/result.json')
    require(probe.get('status') == 'PASS' and probe.get('controller_exit') == 143
            and probe.get('process_states') == {'worker': 'absent', 'detached_child': 'absent'},
            'recorded cancellation probe did not leave both processes absent')
    require(exact(events[-1]['dummy_probe'], probe), 'cancellation probe differs from driver preparation')
    notes = inputs.jsonl('measurement-notes.jsonl')
    return driver['file'], {
        'current': driver, 'original_sha256_recorded_before_revision': original,
        'revision_history': inputs.attachment('driver-preparation.log', events),
        'cancellation_probe': inputs.attachment('cancellation-probe/result.json', probe),
        'cancellation_probe_script': inputs.reference('driver_cancellation_probe.py'),
        'interference_notes': inputs.attachment('measurement-notes.jsonl', notes),
        'scope': ('Original driver SHA is retained from the pre-measurement revision log. '
                  'The cancellation probe is an existing result; this archiver does not rerun it. '
                  'All interference notes and all measured runs are retained without exclusion.'),
    }


def validate_context(preflight, result, seed, variant, driver):
    context, original = preflight['context'], seed['context']
    for key in ('candidate_producer', 'baseline_commit', 'created', 'sources', 'tomoshi_sha256',
                'runtime', 'audit_workers'):
        require(exact(context[key], original[key]), 'trial context differs from local seed: ' + key)
    require(exact(preflight['seed_receipt'], {'bytes': seed['_receipt_bytes'], 'sha256': SEED_RECEIPT_SHA256})
            and preflight['expected_complete_evidence_sha256'] == SEED_EVIDENCE_SHA256,
            'trial seed pointer differs')
    require(exact(preflight['driver'], driver) and exact(result['driver'], driver)
            and exact(result['runtime'], context['runtime']) and exact(result['code'], context['code']),
            'trial preflight/result code, runtime or driver binding differs')
    old, new = original['code'], context['code']
    require(set(old) == set(new), 'trial code identity scope differs')
    for field in ('producer_inputs_sha256', 'ci_helpers', 'frozen_lock'):
        require(exact(new[field], old[field]), 'production/cache identity changed: ' + field)
    if variant == 'serial':
        require(preflight['git_head'] == BASELINE_COMMIT and exact(new, old), 'serial baseline changed')
    else:
        require(set(new['benchmarks']) == set(old['benchmarks']) | {'build_pipeline.py'},
                'unexpected overlap benchmark file scope')
        changed = {name for name in new['benchmarks']
                   if name not in old['benchmarks'] or not exact(new['benchmarks'][name], old['benchmarks'][name])}
        require(changed == {'data-build-performance.py', 'build_pipeline.py'},
                'production or independent auditor changed during overlap experiment')


def read_group(inputs, checks, label, stage, order, comparison, seed, candidate,
               candidate_bytes, pointer, driver, repo):
    prefix = 'trials/' + label + '/'
    plan = inputs.json(prefix + 'plan.json')
    identity = {'label': label, 'stage': stage, 'order': list(order)}
    require(exact({key: plan[key] for key in identity}, identity)
            and exact({key: comparison[key] for key in identity}, identity), 'group plan/comparison identity differs')
    require(plan['cpus'] == [0, 1, 2, 3] and type(plan['production_workers']) is int
            and plan['production_workers'] == 2 and type(plan['audit_workers']) is int
            and plan['audit_workers'] == 2 and exact(plan['driver'], driver), 'fixed CPU/worker/driver plan changed')
    require(set(comparison['runs']) == {'serial', 'overlap'}, 'pair is incomplete or has selected extra results')
    trials, rows, overlap_code = [], [], None
    for position, variant in enumerate(order, 1):
        trial = prefix + str(position) + '-' + variant + '/'
        preflight = inputs.json(trial + 'preflight.json')
        result = inputs.json(trial + 'result.json')
        cleanup = inputs.json(trial + 'cleanup.json')
        controller_name = f'{label}-{position}-{variant}-controller.json'
        controller = inputs.json(controller_name)
        wanted = {'label': label, 'stage': stage, 'variant': variant}
        require(exact({key: preflight[key] for key in wanted}, wanted)
                and type(preflight['position']) is int and preflight['position'] == position
                and exact({key: result[key] for key in wanted}, wanted)
                and type(result['schema']) is int and result['schema'] == 1
                and result['publication_eligible'] is False, 'trial identity or local-only scope differs')
        require(preflight['environment']['affinity'] == plan['cpus'], 'trial did not retain its planned four-CPU affinity')
        require(cleanup['private_state_removed'] is True and cleanup['empty_work_removed'] is True,
                'trial cleanup is incomplete')
        require(controller['label'] == f'{label}-{position}-{variant}'
                and exact(controller, comparison['runs'][variant]['controller'])
                and exact(inputs.files[trial + 'result.json'], comparison['runs'][variant]['result_file']),
                'original trial/controller differs from the completed comparison')
        validate_context(preflight, result, seed, variant, driver)
        require(result['complete_evidence_sha256'] == SEED_EVIDENCE_SHA256
                and result['full_proofs_equal_local_seed'] is True
                and result['final_cache_inventories_equal_seed'] is True, 'trial did not record complete successful checks')
        wall = finite(result['call_wall_seconds'], 'call wall', positive=True)
        require(set(result['cpu_seconds']) == CPU_FIELDS, 'CPU delta scope changed')
        for name, value in result['cpu_seconds'].items():
            finite(value, name)
        close(result['total_cpu_seconds'], sum(result['cpu_seconds'].values()), 'total CPU')
        close(result['average_cpu_cores_used'], result['total_cpu_seconds'] / wall, 'average CPU')
        for key in ('call_wall_seconds', 'total_cpu_seconds', 'average_cpu_cores_used', 'complete_evidence_sha256'):
            require(exact(result[key], comparison['runs'][variant][key]), 'comparison measurement differs: ' + key)
        for field in ('subprocess_wall_seconds', 'sampled_process_tree_peak_rss_bytes',
                      'recovery_call_sampled_peak_rss_bytes', 'rss_samples', 'recovery_call_rss_samples',
                      'sample_interval_seconds', 'maximum_live_processes'):
            finite(controller[field], 'controller/' + field, positive=True)
        require(controller['recovery_call_sampled_peak_rss_bytes'] <= controller['sampled_process_tree_peak_rss_bytes'],
                'recovery-call sampled RSS exceeds the complete worker sampled peak')
        records = result['all_results']
        require(set(records) == set(SCENARIOS[stage]), 'trial scenario scope differs')
        compact_records = {}
        for name in SCENARIOS[stage]:
            record = records[name]
            require(canonical(record['evidence']) == candidate_bytes, 'full proof differs from the local seed: ' + name)
            checks.verify_result(name, record, candidate, preflight['context'])
            require(('scenario_pipeline' in record) is (variant == 'overlap'), 'pipeline trace scope differs')
            compact_records[name] = {**record, 'evidence': copy.deepcopy(pointer)}
        checks.verify_pipeline_records(records)
        if variant == 'overlap':
            trace = records[SCENARIOS[stage][0]]['scenario_pipeline']
            pair = [trace['scenarios'][name] for name in SCENARIOS[stage]]
            require(pair[0]['pid'] != pair[1]['pid'], 'overlapped pair used the same process identity')
            overlap_code = result['code']
            for name, proof in overlap_code['benchmarks'].items():
                require(re.fullmatch('[A-Za-z0-9_-]+\\.py', name), 'unsafe benchmark code file name')
                require(exact(raw_proof(regular_bytes(repo / 'benchmarks' / name)), proof),
                        'archive validator checkout differs from measured overlap code: ' + name)
        compact_result = {**result, 'all_results': compact_records}
        trials.append({'position': position, 'variant': variant,
                       'preflight': inputs.attachment(trial + 'preflight.json', preflight),
                       'controller': inputs.attachment(controller_name, controller),
                       'cleanup': inputs.attachment(trial + 'cleanup.json', cleanup),
                       'result': inputs.attachment(trial + 'result.json', compact_result),
                       'log': inputs.reference(f'{label}-{position}-{variant}.log')})
        rows.append({'group': label, 'stage': stage, 'position': position, 'variant': variant,
                     'call_wall_seconds': wall, 'total_cpu_seconds': result['total_cpu_seconds'],
                     'average_cpu_cores_used': result['average_cpu_cores_used'],
                     'controller_wall_seconds': controller['subprocess_wall_seconds'],
                     'sampled_process_tree_peak_rss_bytes': controller['sampled_process_tree_peak_rss_bytes'],
                     'recovery_call_sampled_peak_rss_bytes': controller['recovery_call_sampled_peak_rss_bytes'],
                     'original_result_file': inputs.reference(trial + 'result.json')})
    before = comparison['runs']['serial']['call_wall_seconds']
    after = comparison['runs']['overlap']['call_wall_seconds']
    saved, improvement = before - after, 100 * (1 - after / before)
    close(comparison['saved_seconds'], saved, label + '/saved seconds')
    close(comparison['improvement_percent'], improvement, label + '/improvement percent')
    group = {'plan': inputs.attachment(prefix + 'plan.json', plan),
             'comparison': inputs.attachment(prefix + 'comparison.json', comparison), 'trials': trials,
             'recomputed_pair': {'serial_wall_seconds': before, 'overlap_wall_seconds': after,
                                 'saved_seconds': saved, 'improvement_percent': improvement}}
    return group, rows, overlap_code


def archive(args):
    if not args.screen_only:
        finite(args.db_max_regression_percent, 'explicit DB maximum regression percent')
    require(not args.output.exists() and not args.output.is_symlink(), 'output must be a new file')
    require(not ({'private', 'work'} & set(args.output.resolve().parts)), 'output must not be inside private/work')
    inputs = Inputs(args.measurements_root)
    selected_groups = GROUPS[:1] if args.screen_only else GROUPS
    comparisons = complete_inputs(inputs, selected_groups)
    checks, validator_reference = validator(args.repo_root)
    seed, proof, proof_bytes, pointer, seed_archive = read_seed(inputs, checks)
    # Keep this convenience value out of the preserved seed receipt document.
    seed_for_validation = {**seed, '_receipt_bytes': inputs.files['seed/receipts/seed.json']['bytes']}
    driver_proof, driver_archive = read_driver(inputs)
    groups, all_runs, overlap_codes = {}, [], []
    for label, stage, order in selected_groups:
        group, rows, code = read_group(inputs, checks, label, stage, order, comparisons[label],
                                      seed_for_validation, proof, proof_bytes, pointer, driver_proof,
                                      args.repo_root.resolve())
        groups[label] = group
        all_runs.extend(rows)
        overlap_codes.append(code)
    require(len(all_runs) == 2 * len(selected_groups)
            and all(exact(code, overlap_codes[0]) for code in overlap_codes),
            'missing trial or overlap implementation changed between measurements')
    percentages = [groups[label]['recomputed_pair']['improvement_percent'] for label, stage, _ in selected_groups
                   if stage == 'json-recovery']
    paired_median = statistics.median(percentages)
    serial_walls = [groups[label]['recomputed_pair']['serial_wall_seconds'] for label, stage, _ in selected_groups
                    if stage == 'json-recovery']
    overlap_walls = [groups[label]['recomputed_pair']['overlap_wall_seconds'] for label, stage, _ in selected_groups
                     if stage == 'json-recovery']
    serial_median, overlap_median = statistics.median(serial_walls), statistics.median(overlap_walls)
    median_wall_improvement = 100 * (1 - overlap_median / serial_median)
    both_improved = all(value > 0 for value in percentages)
    db_improvement = None if args.screen_only else groups['db-screen-ab']['recomputed_pair']['improvement_percent']
    criteria = {
        'mode': 'initial-screen-only' if args.screen_only else 'full-prespecified-comparison',
        'full_gate_evaluated': not args.screen_only,
        'json_pair_improvement_percentages': percentages,
        'json_recorded_pair_count': len(percentages),
        'json_required_pair_count': 2,
        'json_both_pairs_improved': None if args.screen_only else both_improved,
        'json_serial_wall_seconds': serial_walls,
        'json_overlap_wall_seconds': overlap_walls,
        'json_serial_wall_seconds_median': None if args.screen_only else serial_median,
        'json_overlap_wall_seconds_median': None if args.screen_only else overlap_median,
        'json_primary_median_wall_improvement_percent': None if args.screen_only else median_wall_improvement,
        'json_secondary_paired_improvement_percent_median': None if args.screen_only else paired_median,
        'json_required_median_improvement_percent': 5,
        'json_median_requirement_met': None if args.screen_only else median_wall_improvement >= 5,
        'db_improvement_percent': db_improvement,
        'db_max_regression_percent_explicit_cli': args.db_max_regression_percent,
        'db_regression_within_explicit_limit': (None if args.screen_only else
                                               db_improvement >= -args.db_max_regression_percent),
        'method': ('Per-pair improvement is 100*(1-overlap_wall/serial_wall). JSON requires both '
                   'predeclared AB and BA pairs to improve strictly. Its primary threshold is '
                   '100*(1-median([B1wall,B2wall])/median([A1wall,A2wall])) >= 5%, with serial=A '
                   'and overlap=B. The median of paired improvement percentages is retained only '
                   'as a secondary metric and does not replace the primary threshold. DB is compared against the '
                   'caller-supplied maximum regression; there is no default DB threshold.'),
    }
    if args.screen_only:
        passed = percentages[0] >= 5
        criteria.update({
            'initial_screen_required_improvement_percent': 5,
            'initial_screen_improvement_percent': percentages[0],
            'initial_screen_requirement_met': passed,
            'db_threshold_evaluated': False,
            'unexecuted_confirmatory_pairs': ['json-confirm-ba', 'db-screen-ab'],
            'method': ('Explicit first-pair screen: retain both real AB measurements and require at least '
                       '5% improvement before further trials. This mode does not evaluate or relax the '
                       'full two-JSON-pair median-wall gate or the explicitly parameterized DB gate. '
                       'No confirmatory BA or DB measurement is supplied, inferred or manufactured.'),
        })
        for name in ('screen-analysis.json', 'stage-breakdown.json'):
            relative = 'trials/json-screen-ab/' + name
            analysis = inputs.json(relative)
            groups['json-screen-ab'].setdefault('recorded_analysis', {})[name] = inputs.attachment(relative, analysis)
        status = 'SCREEN_PASSED' if passed else 'REJECTED_SCREEN'
    else:
        passed = both_improved and median_wall_improvement >= 5 and criteria['db_regression_within_explicit_limit']
        status = 'PASS' if passed else 'FAIL'
    document = {
        'schema': 1, 'kind': 'compressed-controlled-local-overlap-summary',
        'status': status, 'integrity_status': 'PASS', 'measurement_mode': criteria['mode'],
        'publication_eligible': False, 'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'measurements_root': str(inputs.root), 'generator': {'path': str(Path(__file__).resolve()),
                                                          'file': raw_proof(regular_bytes(Path(__file__)))},
        'repository_result_validator': validator_reference,
        'seed': seed_archive, 'driver': driver_archive,
        'predeclared_groups': [{'label': label, 'stage': stage, 'order': list(order)}
                               for label, stage, order in selected_groups],
        'all_runs_in_executed_order': all_runs, 'groups': groups, 'acceptance': criteria,
        'compression': {
            'complete_seed_evidence': pointer,
            'evidence_objects_checked_and_replaced': 2 * len(all_runs) + 1,
            'full_seed_proof_included': False,
            'replacement_scope': ('Only evidence inside each original all_results scenario and the seed result '
                                  'is replaced. All other phase, audit, profile, cache, pipeline, CPU/RSS and '
                                  'timing fields, plus all plans/comparisons/controllers/preflights, remain intact.'),
            'canonical_equality_verified_before_replacement': True,
        },
        'scope': (
            f'Compressed archive summary of exactly {len(selected_groups)} completed local pair(s) and all '
            f'{len(all_runs)} measured runs, '
            'including unfavorable results and disclosed metadata-I/O interference. The genuine local seed '
            'full proof was read and every scenario proof was compared exactly before replacement by a canonical '
            'SHA/length pointer. Original result/receipt/log files are identified by raw file SHA/length and '
            'are left untouched in scratch; the 2.3 MB original seed proof is not duplicated here. All fixed '
            'driver plans and raw measurement fields are retained. This is not the original full-proof archive, '
            'not a hosted-runtime or complete-workflow speedup claim, and not publication evidence. The recorded '
            'final-cache assertions are preserved from the validated driver; this archiver never opens cache '
            'bodies or private/work directories. Missing or malformed inputs fail without launching or repeating '
            'a measurement. Performance failure still saves every measured result; explicit first-screen '
            'rejection is labeled REJECTED_SCREEN and never stands in for the unevaluated full gate.'
        ),
        'reproduction': {
            'driver': inputs.reference('recovery_screen.py'),
            'baseline_commit': BASELINE_COMMIT, 'seed_evidence_sha256': SEED_EVIDENCE_SHA256,
            'source': 'Preserved preflights, source/lock/code identities, original seed receipts and exact driver plans.',
            'measurement_reexecution_performed_by_archiver': False,
        },
    }
    inputs.unchanged()
    require(exact(raw_proof(regular_bytes(Path(validator_reference['path']))), validator_reference['file']),
            'result validator changed during archiving')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(document, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n')
    print(json.dumps({'status': document['status'], 'output': str(args.output), 'runs_retained': len(all_runs),
                      'initial_screen_improvement_percent': criteria.get('initial_screen_improvement_percent'),
                      'json_primary_median_wall_improvement_percent': criteria['json_primary_median_wall_improvement_percent'],
                      'json_secondary_paired_improvement_percent_median': criteria['json_secondary_paired_improvement_percent_median'],
                      'db_max_regression_percent_explicit_cli': args.db_max_regression_percent,
                      'db_improvement_percent': db_improvement}, ensure_ascii=False, allow_nan=False))
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--measurements-root', type=Path, required=True)
    parser.add_argument('--repo-root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--screen-only', action='store_true',
                        help='retain only the completed initial AB screen; do not evaluate the full three-pair gate')
    parser.add_argument('--db-max-regression-percent', type=float)
    args = parser.parse_args()
    if not args.screen_only and args.db_max_regression_percent is None:
        parser.error('--db-max-regression-percent must be explicitly supplied for the full gate')
    try:
        passed = archive(args)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        parser.exit(1, 'Local result archive rejected: ' + str(error) + '\n')
    if not passed:
        parser.exit(2, 'All completed measurements were preserved; the requested performance gate did not pass.\n')


if __name__ == '__main__':
    main()
