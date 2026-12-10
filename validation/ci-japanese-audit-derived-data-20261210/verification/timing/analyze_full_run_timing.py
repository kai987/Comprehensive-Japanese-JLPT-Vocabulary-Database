#!/usr/bin/env python3
"""Offline observed timing comparison of two complete early-json-seed runs.

This script reads downloaded original metadata and diagnostic JSON only. It
does not run builds, access GitHub, import candidate validators, infer billing,
or model a different DAG. It is not a content/transport acceptance verifier.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
PREVIOUS = ROOT / 'ci-pending-work/verification'
ORDER = (
    'route', 'cold', 'db-seed', 'seed', 'quality', 'db-cache', 'json-seed',
    'json-cache (json-warm)', 'json-cache (json-recovery)', 'assemble',
    'browser', 'full-source',
)
DEPS = {
    'route': [], 'cold': ['route'], 'db-seed': ['route'],
    'seed': ['route', 'cold', 'db-seed'], 'quality': ['route', 'cold'],
    'db-cache': ['route', 'seed'], 'json-seed': ['route', 'db-seed'],
    'json-cache (json-warm)': ['route', 'seed', 'json-seed'],
    'json-cache (json-recovery)': ['route', 'seed', 'json-seed'],
    'assemble': ['route', 'seed', 'db-cache', 'json-seed',
                 'json-cache (json-warm)', 'json-cache (json-recovery)'],
    'browser': ['route', 'cold'],
    'full-source': [name for name in ORDER if name != 'full-source'],
}
STAGE_CASES = {
    'cold': ('baseline', 'candidate'), 'db-seed': ('db-seed',),
    'db-cache': ('db-warm', 'db-partial'), 'json-seed': ('json-seed',),
    'json-warm': ('json-warm',), 'json-recovery': ('json-missing', 'json-corrupt'),
}
SCENARIOS = tuple(name for cases in STAGE_CASES.values() for name in cases)
PROFILE_PHASES = (
    'input_file_proof', 'structural_validation', 'source_loading', 'source_index',
    'editorial_loading', 'sidecar_reads', 'core_reads', 'core_reconstruction',
    'provenance', 'orchestration',
)
PROFILE_COUNTERS = (
    'core_entries', 'core_senses', 'source_records', 'core_files_read',
    'japanese_buckets', 'source_pos_computations', 'source_english_computations',
    'target_projection_computations', 'target_english_computations',
)
MEMORY_FIELDS = ('peak_process_rss_including_validation_mib', 'peak_child_rss_mib')
JST = timezone(timedelta(hours=9), 'JST')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def source(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink(), f'invalid source file: {path}')
    data = path.read_bytes()
    return {'path': str(path.resolve()), 'bytes': len(data),
            'sha256': hashlib.sha256(data).hexdigest()}


def read(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, f'duplicate JSON key in {path}: {key}')
            result[key] = value
        return result

    def number(value):
        parsed = float(value)
        require(math.isfinite(parsed), f'non-finite JSON number in {path}')
        return parsed

    return json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=unique,
                      parse_float=number, parse_constant=number)


def finite(value, label):
    require(type(value) in (int, float) and math.isfinite(value) and value >= 0,
            f'invalid finite nonnegative number: {label}')
    return value


def timestamp(value):
    require(isinstance(value, str), 'timestamp must be a string')
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    require(parsed.tzinfo is not None, f'timestamp has no UTC offset: {value}')
    return parsed


def seconds(later, earlier):
    value = (timestamp(later) - timestamp(earlier)).total_seconds()
    return int(value) if value == int(value) else value


def latest(values):
    return max(values, key=timestamp)


def earliest(values):
    return min(values, key=timestamp)


def overlap(left, right):
    return max(0, seconds(earliest((left['completed_at'], right['completed_at'])),
                          latest((left['started_at'], right['started_at']))))


def stage_for_job(name):
    return {'json-cache (json-warm)': 'json-warm',
            'json-cache (json-recovery)': 'json-recovery'}.get(name, name)


def job_for_stage(stage):
    return {'json-warm': 'json-cache (json-warm)',
            'json-recovery': 'json-cache (json-recovery)'}.get(stage, stage)


def hardware(artifacts, job, run_id, attempt):
    directory = artifacts / f'ci-{stage_for_job(job)}-diagnostics-{run_id}-{attempt}'
    files = sorted(directory.glob('**/hardware.txt'))
    if not files:
        return {'status': 'NOT_RECORDED_OR_NOT_DOWNLOADED'}
    require(len(files) == 1, f'ambiguous hardware for {job}: {files}')
    raw = {}
    for line in files[0].read_text(encoding='utf-8').splitlines():
        if ':' in line:
            key, value = line.split(':', 1)
            # lscpu headings can recur in appended tool output. The known
            # hardware fields themselves must not contradict each other.
            key, value = key.strip(), value.strip()
            if key in raw and key in ('Model name', 'CPU(s)', 'Thread(s) per core',
                                      'Core(s) per socket', 'Socket(s)'):
                require(raw[key] == value, f'contradictory hardware field: {key}')
            raw[key] = value
    keys = {'model': 'Model name', 'logical_cpus': 'CPU(s)',
            'threads_per_core': 'Thread(s) per core',
            'cores_per_socket': 'Core(s) per socket', 'sockets': 'Socket(s)'}
    require(all(key in raw for key in keys.values()), f'incomplete hardware: {files[0]}')
    return {'status': 'RECORDED', **{key: raw[field] for key, field in keys.items()},
            'source': source(files[0])}


def inspect_profile(case, *, required):
    profiles = case.get('audit_profiles', {})
    require(isinstance(profiles, dict), 'audit_profiles must be an object')
    if not profiles:
        require(not required, 'current candidate lacks its Japanese diagnostic profile')
        return {'status': 'NOT_RECORDED'}
    require(set(profiles) == {'japanese_catalog'}, 'unexpected diagnostic profile scope')
    profile = profiles['japanese_catalog']
    require(isinstance(profile, dict)
            and set(profile) == {'schema', 'phases_seconds', 'counters', 'total_seconds'}
            and type(profile['schema']) is int and profile['schema'] == 1,
            'invalid Japanese diagnostic schema')
    phases, counters = profile['phases_seconds'], profile['counters']
    require(isinstance(phases, dict) and set(phases) == set(PROFILE_PHASES), 'invalid diagnostic phases')
    require(isinstance(counters, dict) and set(counters) == set(PROFILE_COUNTERS), 'invalid diagnostic counters')
    for name, value in phases.items():
        finite(value, 'Japanese/' + name)
    total = finite(profile['total_seconds'], 'Japanese/total')
    require(abs(sum(phases.values()) - total) <= 0.000001, 'Japanese phases double count or omit measured time')
    worker = finite(case['audit_seconds']['japanese_catalog'], 'Japanese/worker')
    require(total <= worker + 0.005, 'Japanese diagnostic exceeds its enclosing worker interval')
    require(all(type(value) is int and value >= 0 for value in counters.values()), 'invalid diagnostic counter type')
    proof = case['evidence']['japanese_verification']
    require(counters['core_entries'] == proof['core_entries_checked']
            and counters['source_records'] == proof['source_records_checked'],
            'diagnostic counts differ from independently produced proof')
    require(counters['source_english_computations'] <= counters['source_pos_computations']
            <= counters['source_records'], 'unbounded source-derived cache count')
    require(counters['target_projection_computations'] <= counters['core_senses']
            and counters['target_english_computations'] <= counters['core_senses'],
            'target-derived counts exceed visited senses')
    version = case['evidence']['public_manifest']['version']
    require(counters['core_files_read'] == sum(name.startswith(version + '/entries/')
            for name in case['evidence']['public_files'])
            and counters['japanese_buckets'] == 256, 'incomplete diagnostic file/bucket coverage')
    return {'status': 'RECORDED', **profile,
            'worker_elapsed_seconds': worker,
            'worker_minus_profile_seconds': worker - total}


def case_timings(artifacts, run, report, jobs, *, require_profiles):
    records, contexts = {}, {}
    summaries = {**report['runs'],
                 **{'db-' + key: value for key, value in report['layer_cache_scenarios'].items()},
                 **{'json-' + key: value for key, value in report['export_cache_scenarios'].items()}}
    require(set(summaries) == set(SCENARIOS), 'assembled report does not contain exactly nine scenarios')
    for stage, expected_cases in STAGE_CASES.items():
        filename = stage + '.json' if stage in ('cold', 'db-seed') else 'result.json'
        path = artifacts / f'ci-{stage}-diagnostics-{run["id"]}-{run["run_attempt"]}' / filename
        raw = read(path)
        receipt = source(path)
        require(set(raw['runs']) == set(expected_cases), f'incomplete/extra cases in {stage}')
        context = raw['context']
        require(context['execution_id'] == report['execution']['id'], f'wrong execution in {stage}')
        partial = {key: value for key, value in context.items() if key != 'baseline_producer'}
        contexts[stage] = partial
        for name, case in raw['runs'].items():
            require(name not in records, f'duplicate scenario: {name}')
            summary = {key: value for key, value in case.items() if key != 'evidence'}
            # The immutable pending JSON seed remains null. Only the assembled
            # accepted summary has True after comparison with the cold proof.
            if name == 'json-seed':
                require(raw['kind'] == 'json-seed-pending'
                        and summary['exact_evidence_matches_uncached'] is None,
                        'raw JSON seed must remain pending')
                summary = {**summary, 'exact_evidence_matches_uncached': True}
            require(canonical(summary) == canonical(summaries[name]), f'assembled timing/metadata differs: {name}')
            build = case['phase_seconds']
            audits = case['audit_seconds']
            require(isinstance(build, dict) and isinstance(audits, dict), f'invalid time maps: {name}')
            for field, values in (('phase_seconds', build), ('audit_seconds', audits)):
                for label, value in values.items():
                    finite(value, f'{name}/{field}/{label}')
            grouped, group_wall = set(), 0
            for group in case.get('audit_groups', {}).values():
                members = group['stages']
                require(len(members) == len(set(members)) and not grouped.intersection(members)
                        and set(members) <= set(audits), f'overlapping/unknown audit group: {name}')
                require(type(group['workers']) is int and group['workers'] in (1, 2), f'invalid workers: {name}')
                group_seconds = finite(group['wall_seconds'], f'{name}/group wall')
                require(max((audits[member] for member in members), default=0) <= group_seconds + 0.005,
                        f'group wall shorter than contained worker: {name}')
                grouped.update(members)
                group_wall += group_seconds
            audit_wall = finite(case['audit_wall_seconds'], name + '/audit wall')
            recomputed = round(group_wall + sum(value for key, value in audits.items() if key not in grouped), 3)
            require(audit_wall == recomputed, f'audit wall double counted or changed: {name}')
            subprocess_wall = finite(case['subprocess_wall_seconds'], name + '/subprocess')
            cold = build['cold_build_total']
            require(cold + audit_wall <= subprocess_wall + 0.25, f'build/audit intervals exceed subprocess: {name}')
            memory = {field: finite(case[field], name + '/' + field) if field in case else None
                      for field in MEMORY_FIELDS}
            profile = inspect_profile(case, required=require_profiles and name != 'baseline')
            if name == 'baseline':
                require(not case.get('audit_profiles'), 'baseline unexpectedly has Japanese profiling')
                profile = {'status': 'NOT_APPLICABLE'}
            records[name] = {
                'stage': stage, 'job': job_for_stage(stage),
                'phase_seconds': build, 'audit_seconds': audits,
                'audit_groups': case.get('audit_groups', {}), 'japanese_profile': profile,
                'build_seconds': cold, 'audit_wall_seconds': audit_wall,
                'subprocess_wall_seconds': subprocess_wall,
                'subprocess_minus_build_and_audit_seconds': round(subprocess_wall - cold - audit_wall, 6),
                'memory_mib': memory, 'workers': case.get('workers'),
                'hardware': jobs[job_for_stage(stage)]['hardware'],
                'layer_reuse': case.get('layer_reuse'), 'export_cache_reuse': case.get('export_cache_reuse'),
                'raw_exact_evidence_matches_uncached': case.get('exact_evidence_matches_uncached'),
                'evidence_sha256': digest(case['evidence']), 'source': receipt,
            }
    require(set(records) == set(SCENARIOS), 'not all nine scenario measurements were downloaded')
    require(len({digest(context) for context in contexts.values()}) == 1,
            'stage contexts do not identify the same source/runtime/code/execution')
    return records, next(iter(contexts.values()))


def analyze(run_path, jobs_path, artifacts, *, require_profiles, expected_head=None,
            expected_run_id=None, expected_attempt=None):
    run, payload = read(run_path), read(jobs_path)
    require(run['status'] == 'completed' and run['conclusion'] == 'success', 'run is not complete/success')
    if expected_head is not None:
        require(run['head_sha'] == expected_head, 'unexpected run head SHA')
    if expected_run_id is not None:
        require(run['id'] == expected_run_id, 'unexpected run ID')
    if expected_attempt is not None:
        require(run['run_attempt'] == expected_attempt, 'unexpected run attempt')
    jobs = payload['jobs']
    require(payload['total_count'] == len(jobs) == len(ORDER), 'incomplete attempt jobs metadata')
    require(sorted(job['name'] for job in jobs) == sorted(ORDER), 'changed expanded job set')
    require(all(job['run_id'] == run['id'] and job['run_attempt'] == run['run_attempt']
                and job['head_sha'] == run['head_sha'] for job in jobs), 'mixed run/attempt/head jobs')
    require(all(job['status'] == 'completed' and job['conclusion'] == 'success' for job in jobs),
            'not all twelve jobs succeeded')
    by_name = {job['name']: job for job in jobs}
    run_start, records = run['run_started_at'], {}
    for name in ORDER:
        job = by_name[name]
        ready = latest([by_name[dep]['completed_at'] for dep in DEPS[name]] or [run_start])
        blockers = [dep for dep in DEPS[name] if timestamp(by_name[dep]['completed_at']) == timestamp(ready)]
        created, started, completed = (job[key] for key in ('created_at', 'started_at', 'completed_at'))
        require(seconds(started, ready) >= 0 and seconds(started, created) >= 0
                and seconds(completed, started) >= 0, f'invalid job time order: {name}')
        # A job may be created before its last dependency finishes. Preserve the
        # raw queue interval, but count only post-ready queue time on the path.
        signed_dispatch = seconds(created, ready)
        dispatch = max(0, signed_dispatch)
        queue = seconds(started, latest((created, ready)))
        steps = []
        for step in job['steps']:
            if step['status'] == 'completed' and step.get('started_at') and step.get('completed_at'):
                step_wall = seconds(step['completed_at'], step['started_at'])
                require(step_wall >= 0, f'invalid step interval: {name}/{step["name"]}')
                steps.append({'number': step.get('number'), 'name': step['name'],
                              'conclusion': step['conclusion'], 'started_at': step['started_at'],
                              'completed_at': step['completed_at'], 'wall_seconds': step_wall})
        records[name] = {
            'id': job['id'], 'url': job.get('html_url'), 'needs': DEPS[name],
            'latest_predecessors': blockers, 'dependency_ready_at': ready,
            'created_at': created, 'started_at': started, 'completed_at': completed,
            'wall_seconds': seconds(completed, started),
            'dependency_ready_to_created_signed_seconds': signed_dispatch,
            'dependency_dispatch_seconds': dispatch, 'queue_seconds': queue,
            'raw_created_to_started_seconds': seconds(started, created),
            'pre_ready_created_interval_seconds': max(0, -signed_dispatch),
            'dependency_to_start_wait_seconds': dispatch + queue,
            'run_start_to_dependencies_ready_seconds': seconds(ready, run_start),
            'runner_name': job.get('runner_name'), 'runner_id': job.get('runner_id'),
            'labels': job.get('labels'), 'steps': steps,
            'hardware': hardware(artifacts, name, run['id'], run['run_attempt']),
        }
    critical = ['full-source']
    while records[critical[-1]]['latest_predecessors']:
        critical.append(sorted(records[critical[-1]]['latest_predecessors'])[0])
    critical.reverse()
    final = by_name['full-source']['completed_at']
    require(timestamp(final) == timestamp(latest([job['completed_at'] for job in jobs])),
            'full-source is not the last job')
    elapsed = seconds(final, run_start)
    execution = sum(records[name]['wall_seconds'] for name in critical)
    queue = sum(records[name]['queue_seconds'] for name in critical)
    dispatch = sum(records[name]['dependency_dispatch_seconds'] for name in critical)
    require(abs(elapsed - execution - queue - dispatch) < 0.000001, 'critical path does not account for elapsed')
    report_path = artifacts / f'ci-assembled-diagnostics-{run["id"]}-{run["run_attempt"]}' / 'full-build.json'
    report = read(report_path)
    contract = report['execution']
    require(report['equivalent'] is True and contract['topology'] == 'early-json-seed'
            and contract['builds'] == 9 and contract['candidate_independent_audits'] == 8
            and contract['same_runner_cold_pair'] is True and contract['cache_speedup_comparison'] is False,
            'unexpected final report or topology')
    require(contract['id'].startswith(f'{run["id"]}-{run["run_attempt"]}-'), 'assembled report belongs to another execution')
    cases, context = case_timings(artifacts, run, report, records, require_profiles=require_profiles)
    json_job, cold, seed, db_seed = (by_name[name] for name in ('json-seed', 'cold', 'seed', 'db-seed'))
    build_steps = [step for step in records['json-seed']['steps'] if step['name'].startswith('Build and seal')]
    require(len(build_steps) == 1, 'JSON seed build step missing/ambiguous')
    observations = {
        'db_seed_finished_relative_to_cold_seconds': seconds(db_seed['completed_at'], cold['completed_at']),
        'json_seed_start_after_db_seed_seconds': seconds(json_job['started_at'], db_seed['completed_at']),
        'json_seed_start_relative_to_cold_end_seconds': seconds(json_job['started_at'], cold['completed_at']),
        'json_seed_start_relative_to_strict_reference_end_seconds': seconds(json_job['started_at'], seed['completed_at']),
        'json_seed_cold_job_overlap_seconds': overlap(json_job, cold),
        'json_seed_strict_join_job_overlap_seconds': overlap(json_job, seed),
        'json_seed_build_step': {**build_steps[0],
            'start_relative_to_cold_end_seconds': seconds(build_steps[0]['started_at'], cold['completed_at']),
            'start_relative_to_strict_reference_end_seconds': seconds(build_steps[0]['started_at'], seed['completed_at']),
            'overlap_with_cold_job_seconds': overlap(build_steps[0], cold),
            'overlap_with_strict_join_job_seconds': overlap(build_steps[0], seed)},
    }
    for name in ('json-cache (json-warm)', 'json-cache (json-recovery)'):
        observations[name] = {
            'start_after_strict_reference_seconds': seconds(by_name[name]['started_at'], seed['completed_at']),
            'start_after_json_seed_seconds': seconds(by_name[name]['started_at'], json_job['completed_at']),
        }
    return {
        'run_id': run['id'], 'attempt': run['run_attempt'], 'head_sha': run['head_sha'],
        'url': run['html_url'], 'event': run.get('event'), 'workflow_path': run.get('path'),
        'status': run['status'], 'conclusion': run['conclusion'], 'topology': contract['topology'],
        'run_created_at': run['created_at'], 'run_started_at': run_start,
        'last_job_completed_at': final, 'run_updated_at': run['updated_at'],
        'metadata_updated_after_jobs_seconds': seconds(run['updated_at'], final),
        'run_status_elapsed_seconds': seconds(run['updated_at'], run_start),
        'elapsed_seconds': elapsed,
        'cumulative_job_wall_seconds': sum(job['wall_seconds'] for job in records.values()),
        'cumulative_subprocess_seconds': round(sum(case['subprocess_wall_seconds'] for case in cases.values()), 3),
        'cumulative_audit_wall_seconds': round(sum(case['audit_wall_seconds'] for case in cases.values()), 3),
        'critical_path': critical, 'critical_path_execution_seconds': execution,
        'critical_path_queue_seconds': queue, 'critical_path_dispatch_seconds': dispatch,
        'critical_path_wait_seconds': queue + dispatch, 'observations': observations,
        'jobs': records, 'case_timings': cases,
        'source_runtime_identity': {
            'execution_id': context['execution_id'], 'candidate_producer': context['candidate_producer'],
            'runtime': context['runtime'], 'sources': context['sources'],
            'context_sha256': digest(context), 'code_identity_sha256': digest(context['code']),
        },
        'sources': {'run': source(run_path), 'attempt_jobs': source(jobs_path), 'assembled_report': source(report_path)},
    }


def map_changes(previous, current):
    return {key: {'previous': previous.get(key), 'current': current.get(key),
                  'current_minus_previous': current[key] - previous[key]
                  if key in previous and key in current and previous[key] is not None and current[key] is not None else None}
            for key in sorted(set(previous) | set(current))}


def compare(previous, current):
    cases = {}
    for name in SCENARIOS:
        old, new = previous['case_timings'][name], current['case_timings'][name]
        keys = ('build_seconds', 'audit_wall_seconds', 'subprocess_wall_seconds')
        cases[name] = {
            'intervals_seconds': map_changes({key: old[key] for key in keys}, {key: new[key] for key in keys}),
            'audit_seconds': map_changes(old['audit_seconds'], new['audit_seconds']),
            'build_phase_seconds': map_changes(old['phase_seconds'], new['phase_seconds']),
            'memory_mib': map_changes(old['memory_mib'], new['memory_mib']),
            'canonical_evidence_digest_equal': old['evidence_sha256'] == new['evidence_sha256'],
            'recorded_cpu_model_equal': old['hardware'].get('model') == new['hardware'].get('model')
            if old['hardware']['status'] == new['hardware']['status'] == 'RECORDED' else None,
            'profile_comparison': 'BOTH_RECORDED' if old['japanese_profile']['status'] == new['japanese_profile']['status'] == 'RECORDED'
            else 'PREVIOUS_NOT_RECORDED' if new['japanese_profile']['status'] == 'RECORDED' else 'NOT_APPLICABLE',
        }
        if cases[name]['profile_comparison'] == 'BOTH_RECORDED':
            cases[name]['japanese_profile_phases_seconds'] = map_changes(
                old['japanese_profile']['phases_seconds'], new['japanese_profile']['phases_seconds'])
            cases[name]['japanese_profile_counters'] = map_changes(
                old['japanese_profile']['counters'], new['japanese_profile']['counters'])
    metric_keys = ('elapsed_seconds', 'run_status_elapsed_seconds', 'cumulative_job_wall_seconds',
                   'cumulative_subprocess_seconds', 'cumulative_audit_wall_seconds',
                   'critical_path_execution_seconds', 'critical_path_queue_seconds',
                   'critical_path_dispatch_seconds', 'critical_path_wait_seconds')
    return {
        'classification': 'OBSERVED_BETWEEN_RUN_DIFFERENCE_NOT_CAUSAL_SPEEDUP',
        'metrics': map_changes({key: previous[key] for key in metric_keys}, {key: current[key] for key in metric_keys}),
        'observed_elapsed_reduction_seconds': previous['elapsed_seconds'] - current['elapsed_seconds'],
        'observed_elapsed_reduction_percent': 100 * (previous['elapsed_seconds'] - current['elapsed_seconds']) / previous['elapsed_seconds'],
        'job_wall_seconds': map_changes({name: previous['jobs'][name]['wall_seconds'] for name in ORDER},
                                        {name: current['jobs'][name]['wall_seconds'] for name in ORDER}),
        'scenarios': cases,
    }


def duration(value):
    return f'{int(value) // 60}:{int(value) % 60:02d}'


def display(value):
    return '未记录' if value is None else f'{value:.3f}' if isinstance(value, float) else str(value)


def jst(value):
    return timestamp(value).astimezone(JST).isoformat(timespec='seconds')


def markdown(result):
    old, new, delta = result['previous'], result['current'], result['comparison']
    lines = ['# 完整 CI 正式运行时序对比', '',
             f"本轮 [{new['run_id']}]({new['url']}) attempt {new['attempt']}：**{duration(new['elapsed_seconds'])}（{new['elapsed_seconds']} 秒）**。",
             f"上轮 [{old['run_id']}]({old['url']}) attempt {old['attempt']}：**{duration(old['elapsed_seconds'])}（{old['elapsed_seconds']} 秒）**。",
             f"观测减少 {delta['observed_elapsed_reduction_seconds']} 秒（{delta['observed_elapsed_reduction_percent']:.2f}%）。两轮均为 early-json-seed 拓扑；硬件、负载、调度和传输没有受控，不能把这个差值归因于代码优化。", '',
             '## 时间口径', '',
             f"本轮：{jst(new['run_started_at'])} → {jst(new['last_job_completed_at'])}。表格时间为日本标准时间；JSON 保留 API 原始时间戳。",
             f"计算以最后 full-source job 完成为止，包含排队和派发。API updated_at 另有 {new['metadata_updated_after_jobs_seconds']} 秒状态更新时间，单独保留。",
             'job wall、九次 subprocess 和各审计的累计值各有不同范围，不能相加为 workflow elapsed，也不用于账单/费用推断。', '',
             '## 实际关键路径', '',
             '**本轮：** ' + ' → '.join(new['critical_path']), '',
             f"执行 {new['critical_path_execution_seconds']} + 派发 {new['critical_path_dispatch_seconds']} + 就绪后队列 {new['critical_path_queue_seconds']} = **{new['elapsed_seconds']} 秒**。", '',
             '**上轮：** ' + ' → '.join(old['critical_path']), '',
             f"执行 {old['critical_path_execution_seconds']} + 派发 {old['critical_path_dispatch_seconds']} + 就绪后队列 {old['critical_path_queue_seconds']} = **{old['elapsed_seconds']} 秒**。",
             '按每个节点实际最后完成的前置任务回溯；并列阻塞者全部记在 JSON，显示路径按名称稳定选取。本报告没有另一套 DAG 的静态重放。', '',
             '## 十二个 job', '',
             '| Job | 本轮启动 JST | 本轮完成 JST | 旧 wall/s | 新 wall/s | 新派发/s | 新就绪后队列/s |',
             '|---|---|---|---:|---:|---:|---:|']
    for name in ORDER:
        job = new['jobs'][name]
        lines.append(f"| {name} | {jst(job['started_at'])} | {jst(job['completed_at'])} | {old['jobs'][name]['wall_seconds']} | {job['wall_seconds']} | {job['dependency_dispatch_seconds']} | {job['queue_seconds']} |")
    lines += ['', f"累计 job wall：{old['cumulative_job_wall_seconds']} → {new['cumulative_job_wall_seconds']} 秒。",
              f"九次 subprocess 累计：{old['cumulative_subprocess_seconds']} → {new['cumulative_subprocess_seconds']} 秒；审计非重叠区间累计：{old['cumulative_audit_wall_seconds']} → {new['cumulative_audit_wall_seconds']} 秒。", '',
              '## 九个实际场景', '',
              '| 场景 | 旧 subprocess/s | 新 subprocess/s | 旧 build/s | 新 build/s | 旧 audit wall/s | 新 audit wall/s |',
              '|---|---:|---:|---:|---:|---:|---:|']
    for name in SCENARIOS:
        a, b = old['case_timings'][name], new['case_timings'][name]
        lines.append(f"| {name} | {a['subprocess_wall_seconds']} | {b['subprocess_wall_seconds']} | {a['build_seconds']} | {b['build_seconds']} | {a['audit_wall_seconds']} | {b['audit_wall_seconds']} |")
    lines += ['', '## 日语审计与所在并行组', '',
              '| 场景 | 旧 Japanese/s | 新 Japanese/s | 旧 optional wall/s | 新 optional wall/s | 新 profile total/s |',
              '|---|---:|---:|---:|---:|---:|']
    for name in SCENARIOS[1:]:
        a, b = old['case_timings'][name], new['case_timings'][name]
        lines.append(f"| {name} | {a['audit_seconds']['japanese_catalog']} | {b['audit_seconds']['japanese_catalog']} | {a['audit_groups']['optional_layers']['wall_seconds']} | {b['audit_groups']['optional_layers']['wall_seconds']} | {display(b['japanese_profile'].get('total_seconds'))} |")
    lines += ['', '并行组 wall 替代组内 worker 时间之和；profile 是 Japanese worker 内部区间，不再加入任何 wall 总计。profile 不含末尾诊断字典写入及返回清理。', '',
              '### 本轮分阶段诊断', '',
              '上轮没有这些分阶段诊断，不能以零值补齐或计算对应提速。下面为本轮八次审计的诊断累计；逐场景阶段和九项计数完整保存在 JSON。', '',
              '| 日语审计阶段 | 八次累计/s |', '|---|---:|']
    for phase in PROFILE_PHASES:
        values = [new['case_timings'][name]['japanese_profile']['phases_seconds'][phase] for name in SCENARIOS[1:]]
        lines.append(f'| {phase} | {sum(values):.3f} |')
    lines += ['', '## 内存高水位', '',
              '保留原始 parent/process 与 child RSS 字段。它们不是整个进程树同一时刻的峰值，不能相加；child 高水位也不能直接解释为 Japanese worker 专属用量。', '',
              '| 场景 | 旧 process MiB | 新 process MiB | 旧 child MiB | 新 child MiB |',
              '|---|---:|---:|---:|---:|']
    for name in SCENARIOS:
        a, b = old['case_timings'][name]['memory_mib'], new['case_timings'][name]['memory_mib']
        lines.append(f'| {name} | {display(a[MEMORY_FIELDS[0]])} | {display(b[MEMORY_FIELDS[0]])} | {display(a[MEMORY_FIELDS[1]])} | {display(b[MEMORY_FIELDS[1]])} |')
    lines += ['', '## 记录的硬件', '',
              '| Job | 上轮 CPU | 本轮 CPU | 本轮逻辑 CPU / 每核线程 |', '|---|---|---|---|']
    for name in ORDER:
        a, b = old['jobs'][name]['hardware'], new['jobs'][name]['hardware']
        if a['status'] == b['status'] == 'NOT_RECORDED_OR_NOT_DOWNLOADED':
            continue
        lines.append(f"| {name} | {a.get('model', '未记录或未下载')} | {b.get('model', '未记录或未下载')} | {b.get('logical_cpus', '未知')} / {b.get('threads_per_core', '未知')} |")
    obs = new['observations']
    lines += ['', 'CPU 型号相同也不证明物理 runner、频率或宿主负载相同。缺失硬件信息保持未知。', '',
              '## 实际调度重叠', '',
              f"本轮 JSON seed job 与 cold 重叠 {obs['json_seed_cold_job_overlap_seconds']} 秒，与 strict join 重叠 {obs['json_seed_strict_join_job_overlap_seconds']} 秒。",
              f"JSON seed 构建步骤与 cold/strict join 的重叠分别为 {obs['json_seed_build_step']['overlap_with_cold_job_seconds']}/{obs['json_seed_build_step']['overlap_with_strict_join_job_seconds']} 秒。job 提前开始不自动等于构建提前。",
              '旧/新完整步骤时间、依赖齐备时刻、创建到启动的原始队列区间及 warm/recovery 前置等待均保留在 JSON。', '',
              '## 验证边界', '',
              '本分析器核对完整 attempt/job 集合、原始场景与 assembled 汇总的一致性、阶段时间归总和 profile 的诊断约束。它不替代原始 ZIP、源数据、完整 canonical proof、质量/浏览器或发布门禁的独立验收。所有输入原件和分析器本身的 bytes/SHA-256 均写入 JSON；没有执行新构建、访问远程服务或重放其他 DAG。', '']
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--jobs', type=Path, required=True)
    parser.add_argument('--artifacts', type=Path, required=True)
    parser.add_argument('--expected-head', required=True)
    parser.add_argument('--expected-run-id', type=int)
    parser.add_argument('--expected-attempt', type=int)
    parser.add_argument('--previous-run', type=Path, default=PREVIOUS / 'run-48507556697-attempt1.json')
    parser.add_argument('--previous-jobs', type=Path, default=PREVIOUS / 'jobs-48507556697-attempt1.json')
    parser.add_argument('--previous-artifacts', type=Path, default=PREVIOUS / 'artifacts-48507556697-attempt1')
    parser.add_argument('--previous-head', default='1461e4b90d5546ad5adcef1c4875b4ed3496ca25')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    require(not args.output.exists() and not args.output.with_suffix('.md').exists(),
            'output exists; use a new output filename to preserve earlier receipts')
    previous = analyze(args.previous_run, args.previous_jobs, args.previous_artifacts,
                       require_profiles=False, expected_head=args.previous_head)
    current = analyze(args.run, args.jobs, args.artifacts, require_profiles=True,
                      expected_head=args.expected_head, expected_run_id=args.expected_run_id,
                      expected_attempt=args.expected_attempt)
    require(previous['run_id'] != current['run_id'] or previous['attempt'] != current['attempt'],
            'comparison requires two different run attempts')
    result = {'schema': 2, 'kind': 'observed-full-run-timing-comparison', 'status': 'PASS',
              'previous': previous, 'current': current, 'comparison': compare(previous, current),
              'method': {
                  'topology': 'Both runs are actual early-json-seed; no dependency-only replay or hypothetical speedup.',
                  'elapsed': 'run_started_at through last full-source completed_at, including all queue and dispatch.',
                  'job_wall': 'completed_at minus started_at; sum is cumulative job occupancy, not elapsed or billing.',
                  'critical_path': 'Backtrack actual latest-finishing declared predecessor; tied blockers are all retained.',
                  'dependency_dispatch': 'max(0, created_at minus dependency_ready_at).',
                  'queue': 'started_at minus max(created_at, dependency_ready_at); raw created-to-start is separately retained.',
                  'audit_wall': 'Group wall replaces overlapping worker intervals; diagnostic subphases add no wall time.',
                  'build_phases': 'Raw phase fields overlap by design; no sum of all phase fields is presented.',
                  'memory': 'Original process/child RSS high-water metrics are separate, not additive process-tree peaks.',
                  'profiles': 'Current candidate profiles required; absent previous profiles mean unrecorded, never zero.',
                  'causality': 'Hosted-run differences include CPU/host/load/scheduling/transfer effects; no causal speedup claim.',
                  'boundaries': 'Timing/accounting only; complete content, transport, QA, browser, and publication acceptance remain separate.',
              }, 'analyzer': source(Path(__file__))}
    rendered = markdown(result)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    with args.output.with_suffix('.md').open('x', encoding='utf-8') as stream:
        stream.write(rendered)
    print(json.dumps({'status': 'PASS', 'output': str(args.output.resolve()),
                      'previous_elapsed_seconds': previous['elapsed_seconds'],
                      'current_elapsed_seconds': current['elapsed_seconds'],
                      'critical_path': current['critical_path'],
                      'observed_elapsed_reduction_seconds': result['comparison']['observed_elapsed_reduction_seconds'],
                      'classification': result['comparison']['classification']}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
