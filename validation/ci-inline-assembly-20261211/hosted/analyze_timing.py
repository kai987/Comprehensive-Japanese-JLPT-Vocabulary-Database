#!/usr/bin/env python3
"""Read completed GitHub evidence and explain the actual hosted critical path.

This offline diagnostic consumes a caller-supplied, preserved workflow file.
It binds every API job to the requested run/head/attempt, but does not itself
fetch GitHub data, authenticate that workflow checkout, or validate catalog
proofs. PyYAML is used with a string-only, duplicate-rejecting loader.
"""

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import re

import yaml


REPOSITORY = 'kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database'
WORKFLOW_PATH = '.github/workflows/data-build-performance.yml'
LOGICAL_JOBS = {'route', 'cold', 'seed', 'quality', 'db-cache', 'json-cache',
                'browser', 'full-source'}
PHYSICAL_JOBS = (LOGICAL_JOBS - {'json-cache'}) | {
    'json-cache (json-warm)', 'json-cache (json-recovery)'}
PR81_PHYSICAL_JOBS = PHYSICAL_JOBS | {'assemble'}
PR81 = {'run_id': 48549376371, 'head_sha': 'a6867cca7cba35f017037f07f3d24e5d81574997',
        'attempt': 1, 'elapsed_seconds': 1258}
PR78 = {'run_id': 48525334018, 'head_sha': '92a6a100d497e88beb091fc882a23a2a2a56fad7',
        'attempt': 1, 'elapsed_seconds': 1170}
BRANCH_STEPS = {
    'db-cache': 'Verify the isolated warm and partial database recovery chain',
    'json-cache (json-warm)': 'Verify the private JSON cache branch',
    'json-cache (json-recovery)': 'Verify the private JSON cache branch',
}
BUILD_STEPS = set(BRANCH_STEPS.values()) | {
    'Compare the cold builds sequentially on the same runner',
    'Build the isolated database seed pending cold-candidate comparison',
    'Build and seal the pending JSON cache on this runner',
}
ASSEMBLY_FETCH_STEP = 'Fetch every exact run-local result and enforce archive digests'
ASSEMBLY_VERIFY_STEP = 'Require all nine complete and equivalent scenarios'
GATE_STEP = 'Enforce every selected verification result'
RESTORE_STEP = 'Restore the fully accepted candidate'
PUBLICATION_STEP = 'Prepare a publication-eligible catalog only after every full gate'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(isinstance(key, str) and key not in result, 'duplicate or non-string mapping key')
        result[key] = value
    return result


class WorkflowLoader(yaml.BaseLoader):
    pass


WorkflowLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
                              lambda loader, node: unique(loader.construct_pairs(node)))


def load_json(path):
    def bad(value):
        raise ValueError('non-finite JSON constant: ' + value)
    return json.loads(Path(path).read_bytes(), object_pairs_hook=unique, parse_constant=bad)


def file_info(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink(), 'input must be a regular file: ' + str(path))
    raw = path.read_bytes()
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def stamp(value):
    require(isinstance(value, str), 'timestamp must be a string')
    result = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    require(result.utcoffset() == dt.timedelta(0), 'timestamp must include UTC')
    return result


def seconds(start, end):
    result = (stamp(end) - stamp(start)).total_seconds()
    require(result >= 0, 'negative interval: ' + start + ' -> ' + end)
    return result


def workflow_graph(path):
    document = yaml.load(Path(path).read_text(), Loader=WorkflowLoader)
    require(isinstance(document, dict) and isinstance(document.get('jobs'), dict), 'missing workflow jobs')
    jobs = document['jobs']
    require(set(jobs) == LOGICAL_JOBS, 'workflow logical job set changed')
    dependencies, expansion = {}, {}
    for name, body in jobs.items():
        require(isinstance(body, dict) and 'name' not in body, 'unexpected custom job name: ' + name)
        needs = body.get('needs', [])
        if isinstance(needs, str):
            needs = [needs]
        require(isinstance(needs, list) and all(isinstance(need, str) for need in needs)
                and len(set(needs)) == len(needs) and set(needs) <= LOGICAL_JOBS
                and name not in needs, 'invalid declared needs: ' + name)
        dependencies[name] = needs
        matrix = body.get('strategy', {}).get('matrix')
        if name == 'json-cache':
            require(matrix == {'stage': ['json-warm', 'json-recovery']}, 'JSON matrix changed')
            expansion[name] = [name + ' (' + stage + ')' for stage in matrix['stage']]
        else:
            require(matrix is None, 'unexpected matrix: ' + name)
            expansion[name] = [name]
    graph = {physical: [parent for need in dependencies[logical] for parent in expansion[need]]
             for logical in jobs for physical in expansion[logical]}
    require(set(graph) == PHYSICAL_JOBS, 'physical workflow job set changed')
    require(len(graph) == 9 and set(graph['full-source']) == PHYSICAL_JOBS - {'full-source'},
            'full-source must directly join all eight upstream physical jobs')
    check_graph(graph)
    for physical, step_name in BRANCH_STEPS.items():
        steps = jobs[physical.split(' (', 1)[0]].get('steps', [])
        require(sum(step.get('name') == step_name for step in steps) == 1,
                'branch command step is missing or ambiguous: ' + physical)
    final_steps = jobs['full-source'].get('steps', [])
    for name in (ASSEMBLY_FETCH_STEP, ASSEMBLY_VERIFY_STEP, GATE_STEP, RESTORE_STEP, PUBLICATION_STEP):
        require(sum(step.get('name') == name for step in final_steps) == 1,
                'same-job assembly/publication step is missing or ambiguous: ' + name)
    return document, graph


def check_graph(graph):
    done = set()
    while len(done) != len(graph):
        ready = {name for name, needs in graph.items() if name not in done and set(needs) <= done}
        require(ready, 'dependency graph is cyclic or references an absent job')
        done.update(ready)


def normalized_steps(job):
    require(isinstance(job.get('steps'), list) and job['steps'], 'missing step timestamps: ' + job['name'])
    rows, last_number, previous_end = [], 0, job['started_at']
    for step in job['steps']:
        require(isinstance(step, dict) and isinstance(step.get('name'), str)
                and type(step.get('number')) is int and step['number'] > last_number
                and step.get('status') == 'completed', 'invalid or unordered job step: ' + job['name'])
        last_number = step['number']
        start, end = step.get('started_at'), step.get('completed_at')
        if start is None or end is None:
            require(start is None and end is None and step.get('conclusion') == 'skipped',
                    'incomplete timestamps for a non-skipped step')
            duration = None
        else:
            duration = seconds(start, end)
            require(stamp(previous_end) <= stamp(start) <= stamp(end) <= stamp(job['completed_at']),
                    'step timestamps overlap or escape the job: ' + job['name'] + '/' + step['name'])
            previous_end = end
        rows.append({**step, 'duration_seconds': duration})
    require(sum(step['duration_seconds'] or 0 for step in rows) <= seconds(job['started_at'], job['completed_at']),
            'recorded steps exceed total job time')
    return rows


def derive(run, payload, document, graph, *, repository, run_id, attempt, head):
    require(type(run.get('id')) is int and run['id'] == run_id
            and type(run.get('run_attempt')) is int and run['run_attempt'] == attempt
            and run.get('head_sha') == head, 'run identity mismatch')
    require(run.get('repository', {}).get('full_name') == repository
            and run.get('path') == WORKFLOW_PATH and run.get('name') == document['name']
            and run.get('html_url') == f'https://github.com/{repository}/actions/runs/{run_id}',
            'repository/workflow identity mismatch')
    require(run.get('status') == 'completed' and run.get('conclusion') == 'success',
            'timing requires a final successful workflow run')
    raw_jobs = payload.get('jobs')
    require(set(graph) == PHYSICAL_JOBS and len(graph) == 9, 'candidate graph must contain exactly nine jobs')
    require(type(payload.get('total_count')) is int and payload['total_count'] == 9
            and isinstance(raw_jobs, list) and len(raw_jobs) == 9, 'need the complete nine-job candidate attempt')
    require(all(isinstance(job, dict) for job in raw_jobs), 'invalid job object')
    by_name = {job.get('name'): job for job in raw_jobs}
    require(set(by_name) == PHYSICAL_JOBS and len(by_name) == len(raw_jobs), 'actual job names differ')
    identifiers = [job.get('id') for job in raw_jobs]
    require(all(type(value) is int and value > 0 for value in identifiers)
            and len(set(identifiers)) == 9, 'duplicate or invalid job ID')
    rows = {}
    for name, job in by_name.items():
        require(type(job.get('run_id')) is int and job['run_id'] == run_id
                and type(job.get('run_attempt')) is int and job['run_attempt'] == attempt
                and job.get('head_sha') == head
                and job.get('workflow_name') == document['name']
                and job.get('run_url') == f'https://api.github.com/repos/{repository}/actions/runs/{run_id}',
                'job belongs to another run/head/attempt: ' + name)
        require(job.get('status') == 'completed' and job.get('conclusion') == 'success',
                'required job did not succeed: ' + name)
        require(stamp(run['run_started_at']) <= stamp(job['started_at']), 'job starts before workflow')
        latest = max(graph[name], key=lambda other: (stamp(by_name[other]['completed_at']), other), default=None)
        ready = by_name[latest]['completed_at'] if latest else run['run_started_at']
        rows[name] = {key: job[key] for key in ('id', 'name', 'status', 'conclusion', 'started_at', 'completed_at')}
        rows[name].update(duration_seconds=seconds(job['started_at'], job['completed_at']),
                          dependencies=graph[name], latest_finishing_dependency=latest, ready_at=ready,
                          ready_dispatch_wait_seconds=seconds(ready, job['started_at']), steps=normalized_steps(job),
                          runner={key: job.get(key) for key in ('runner_id', 'runner_name', 'runner_group_id', 'labels')})
    terminal = rows['full-source']['completed_at']
    require(stamp(terminal) == max(stamp(job['completed_at']) for job in raw_jobs),
            'full-source is not the last completed job')
    require(stamp(terminal) <= stamp(run['updated_at']), 'run update precedes final job completion')
    path, name = [], 'full-source'
    while name is not None:
        require(name not in path, 'critical path has a cycle')
        path.append(name)
        name = rows[name]['latest_finishing_dependency']
    path.reverse()
    execution = sum(rows[name]['duration_seconds'] for name in path)
    waits = sum(rows[name]['ready_dispatch_wait_seconds'] for name in path)
    elapsed = seconds(run['run_started_at'], terminal)
    require(abs(execution + waits - elapsed) <= 0.000001, 'critical execution and waits do not reconcile')
    return {'run_id': run_id, 'head_sha': head, 'attempt': attempt, 'url': run['html_url'],
            'status': run['status'], 'conclusion': run['conclusion'], 'created_at': run['created_at'],
            'run_started_at': run['run_started_at'], 'updated_at': run['updated_at'],
            'last_job_completed_at': terminal,
            'trigger_to_workflow_start_seconds': seconds(run['created_at'], run['run_started_at']),
            'trigger_to_completion_seconds': seconds(run['created_at'], terminal),
            'elapsed_seconds': elapsed, 'actual_job_count': len(rows), 'critical_path': path,
            'critical_execution_seconds': execution, 'critical_ready_dispatch_wait_seconds': waits,
            'aggregate_job_execution_seconds': sum(row['duration_seconds'] for row in rows.values()),
            'aggregate_job_ready_dispatch_wait_seconds': sum(row['ready_dispatch_wait_seconds'] for row in rows.values()),
            'critical_path_rows': [{key: value for key, value in rows[name].items() if key != 'steps'} for name in path],
            'jobs': list(rows.values())}


def category(name):
    if name == 'Fetch the exact cold result with bounded current-run verification':
        return 'cold_artifact_verification_and_internal_wait'
    if name in BUILD_STEPS:
        return 'build_and_independent_audits'
    if name == ASSEMBLY_VERIFY_STEP:
        return 'complete_report_assembly_and_verification'
    if name == GATE_STEP:
        return 'upstream_gate_verification'
    if name in (RESTORE_STEP, PUBLICATION_STEP):
        return 'catalog_restore_and_publication_validation'
    if name == 'Run ./.github/actions/verified-build-inputs':
        return 'runtime_and_verified_source_setup'
    if name.startswith('Run actions/upload-artifact'):
        return 'artifact_upload'
    if name.startswith('Run actions/download-artifact') or name.startswith('Fetch every exact run-local result'):
        return 'artifact_download_and_verification'
    if name in ('Set up job', 'Run actions/checkout@v4', 'Run actions/setup-python@v5') or name.startswith('Run python -m pip install'):
        return 'other_runner_and_runtime_setup'
    return 'other_recorded_steps'


def totals(jobs):
    result = {}
    for job in jobs:
        recorded = 0
        for step in job['steps']:
            value = step['duration_seconds']
            if value is None:
                continue
            kind = category(step['name'])
            result[kind] = result.get(kind, 0) + value
            recorded += value
        require(recorded <= job['duration_seconds'], 'historical steps exceed job duration')
        key = 'job_time_outside_recorded_steps'
        result[key] = result.get(key, 0) + job['duration_seconds'] - recorded
    return result


def historical(path, field, identity):
    value = load_json(path)[field]
    require(all(value.get(key) == expected for key, expected in identity.items()), 'wrong historical timing reference')
    require(value.get('status') == 'completed' and value.get('conclusion') == 'success', 'unsuccessful historical reference')
    require(seconds(value['run_started_at'], value['last_job_completed_at']) == identity['elapsed_seconds'],
            'historical elapsed does not match timestamps')
    return value


def branch_comparisons(baseline, candidate):
    before = {job['name']: job for job in baseline['jobs']}
    after = {job['name']: job for job in candidate['jobs']}
    result = {}
    for job_name, step_name in BRANCH_STEPS.items():
        steps = []
        for jobs in (before, after):
            matches = [step for step in jobs[job_name]['steps'] if step['name'] == step_name]
            require(len(matches) == 1 and matches[0]['conclusion'] == 'success'
                    and matches[0]['duration_seconds'] > 0, 'missing successful branch command: ' + job_name)
            steps.append({key: matches[0][key] for key in ('name', 'started_at', 'completed_at', 'duration_seconds')})
        result[job_name] = {'baseline_step': steps[0], 'candidate_step': steps[1],
                            'step_delta_seconds': steps[1]['duration_seconds'] - steps[0]['duration_seconds'],
                            'step_improvement_percent': 100 * (1 - steps[1]['duration_seconds'] / steps[0]['duration_seconds']),
                            'job_delta_seconds': after[job_name]['duration_seconds'] - before[job_name]['duration_seconds'],
                            'ready_dispatch_wait_delta_seconds': after[job_name]['ready_dispatch_wait_seconds'] - before[job_name]['ready_dispatch_wait_seconds']}
    return result


def named_successful_step(job, name):
    matches = [step for step in job['steps'] if step['name'] == name]
    require(len(matches) == 1 and matches[0]['status'] == 'completed'
            and matches[0]['conclusion'] == 'success'
            and type(matches[0]['duration_seconds']) in (int, float)
            and matches[0]['duration_seconds'] >= 0,
            'missing successful assembly/publication step: ' + job['name'] + '/' + name)
    step = matches[0]
    require(seconds(step['started_at'], step['completed_at']) == step['duration_seconds'],
            'assembly/publication step duration differs from timestamps')
    return {key: step[key] for key in ('name', 'started_at', 'completed_at', 'duration_seconds')}


def assembly_comparison(baseline, candidate):
    """Compare actual finalization intervals, without estimating a new queue."""
    before = {job['name']: job for job in baseline['jobs']}
    after = {job['name']: job for job in candidate['jobs']}
    old_assembly, old_final, new_final = before['assemble'], before['full-source'], after['full-source']
    require('assemble' not in after and old_final['latest_finishing_dependency'] == 'assemble'
            and old_final['ready_at'] == old_assembly['completed_at'],
            'PR81 finalization handoff differs from its actual recorded path')
    old_execution = old_assembly['duration_seconds'] + old_final['duration_seconds']
    old_handoff = seconds(old_assembly['completed_at'], old_final['started_at'])
    require(old_handoff == old_final['ready_dispatch_wait_seconds'], 'PR81 handoff gap does not match readiness')
    old_waits = old_assembly['ready_dispatch_wait_seconds'] + old_handoff
    old_span = seconds(old_assembly['started_at'], old_final['completed_at'])
    old_ready_span = seconds(old_assembly['ready_at'], old_final['completed_at'])
    new_ready_span = seconds(new_final['ready_at'], new_final['completed_at'])
    require(old_span == old_execution + old_handoff and old_ready_span == old_execution + old_waits
            and new_ready_span == new_final['duration_seconds'] + new_final['ready_dispatch_wait_seconds'],
            'finalization execution/wait intervals do not reconcile')
    upstream = set(old_assembly['dependencies']) | (set(old_final['dependencies']) - {'assemble'})
    old_upstream_latest = max(upstream, key=lambda name: (stamp(before[name]['completed_at']), name))
    require(before[old_upstream_latest]['completed_at'] == old_assembly['ready_at']
            and upstream == set(new_final['dependencies']),
            'the finalization comparison does not join the same upstream jobs')
    commands = {}
    for name in (ASSEMBLY_FETCH_STEP, ASSEMBLY_VERIFY_STEP, GATE_STEP, RESTORE_STEP, PUBLICATION_STEP):
        old_job = old_assembly if name in (ASSEMBLY_FETCH_STEP, ASSEMBLY_VERIFY_STEP) else old_final
        old_step, new_step = named_successful_step(old_job, name), named_successful_step(new_final, name)
        commands[name] = {'baseline_job': old_job['name'], 'baseline_step': old_step,
                          'candidate_job': 'full-source', 'candidate_step': new_step,
                          'delta_seconds': new_step['duration_seconds'] - old_step['duration_seconds']}
    old_assembly_to_restore = seconds(commands[ASSEMBLY_VERIFY_STEP]['baseline_step']['completed_at'],
                                     commands[RESTORE_STEP]['baseline_step']['started_at'])
    new_assembly_to_restore = seconds(commands[ASSEMBLY_VERIFY_STEP]['candidate_step']['completed_at'],
                                     commands[RESTORE_STEP]['candidate_step']['started_at'])
    categories = {'baseline_assemble_plus_full_source': totals([old_assembly, old_final]),
                  'candidate_full_source': totals([new_final])}
    category_names = set(categories['baseline_assemble_plus_full_source']) | set(categories['candidate_full_source'])
    return {'scope': 'Actual old assemble plus old full-source execution versus actual new full-source execution, for the same upstream job set. The old 2-job span includes its observed inter-job gap. Ready-to-final spans also include dispatch after the latest upstream dependency; these are separately compared and never assumed to be invariant.',
            'same_upstream_jobs': sorted(upstream),
            'baseline': {'jobs': ['assemble', 'full-source'],
                         'individual_job_execution_seconds': {
                             'assemble': old_assembly['duration_seconds'],
                             'full-source': old_final['duration_seconds']},
                         'job_execution_seconds': old_execution,
                         'first_job_started_at': old_assembly['started_at'],
                         'completed_at': old_final['completed_at'],
                         'first_start_to_final_completion_seconds': old_span,
                         'latest_upstream_job': old_upstream_latest,
                         'ready_at': old_assembly['ready_at'],
                         'upstream_ready_to_final_completion_seconds': old_ready_span,
                         'initial_ready_dispatch_wait_seconds': old_assembly['ready_dispatch_wait_seconds'],
                         'inter_job_handoff_count': 1,
                         'inter_job_handoff_seconds': old_handoff,
                         'total_ready_dispatch_wait_seconds': old_waits},
            'candidate': {'jobs': ['full-source'],
                          'job_execution_seconds': new_final['duration_seconds'],
                          'started_at': new_final['started_at'], 'completed_at': new_final['completed_at'],
                          'latest_upstream_job': new_final['latest_finishing_dependency'],
                          'ready_at': new_final['ready_at'],
                          'upstream_ready_to_final_completion_seconds': new_ready_span,
                          'ready_dispatch_wait_seconds': new_final['ready_dispatch_wait_seconds'],
                          'inter_job_handoff_count': 0},
            'delta_seconds': {'job_execution': new_final['duration_seconds'] - old_execution,
                              'job_start_to_final_completion': new_final['duration_seconds'] - old_span,
                              'upstream_ready_to_final_completion': new_ready_span - old_ready_span,
                              'ready_dispatch_wait_total': new_final['ready_dispatch_wait_seconds'] - old_waits},
            'assembly_step_completion_to_catalog_restore_start': {
                'baseline_seconds': old_assembly_to_restore, 'candidate_seconds': new_assembly_to_restore,
                'delta_seconds': new_assembly_to_restore - old_assembly_to_restore,
                'scope': 'Observed step-to-step interval, including intervening work and any old job handoff; not a pure scheduler-queue measurement.'},
            'named_step_comparisons': commands, 'step_categories': categories,
            'step_category_delta_seconds': {name: categories['candidate_full_source'].get(name, 0)
                                           - categories['baseline_assemble_plus_full_source'].get(name, 0)
                                           for name in sorted(category_names)},
            'handoff_caveat': 'One separately scheduled job boundary is removed. The former observed handoff gap is reported from PR81 only; it is not an estimated saving and is not substituted for the actual candidate dispatch wait.'}


def report_for(args):
    analyzer_input = file_info(Path(__file__))
    inputs = {name: file_info(getattr(args, name)) for name in ('run', 'jobs', 'workflow', 'pr81_timing', 'pr78_timing')}
    document, graph = workflow_graph(args.workflow)
    candidate = derive(load_json(args.run), load_json(args.jobs), document, graph,
                       repository=args.repository, run_id=args.run_id, attempt=args.run_attempt, head=args.head)
    baseline = historical(args.pr81_timing, 'candidate', PR81)
    old_reference = historical(args.pr78_timing, 'baseline', PR78)
    require({row['name'] for row in baseline['jobs']} == PR81_PHYSICAL_JOBS
            and baseline.get('actual_job_count') == 10 and len(baseline['jobs']) == 10,
            'PR81 actual job scope differs')
    require(stamp(baseline['last_job_completed_at']) == max(stamp(row['completed_at']) for row in baseline['jobs'])
            and baseline['last_job_completed_at'] == next(row['completed_at'] for row in baseline['jobs']
                                                        if row['name'] == 'full-source'),
            'PR81 completion is not the last of its ten jobs')
    require(seconds(baseline['created_at'], baseline['last_job_completed_at'])
            == baseline['trigger_to_completion_seconds'], 'PR81 trigger-to-completion interval differs')
    critical = {label: [job for job in version['jobs'] if job['name'] in version['critical_path']]
                for label, version in (('baseline', baseline), ('candidate', candidate))}
    deltas = {key: candidate[key] - baseline[key] for key in (
        'elapsed_seconds', 'trigger_to_completion_seconds', 'critical_execution_seconds',
        'critical_ready_dispatch_wait_seconds', 'aggregate_job_execution_seconds',
        'aggregate_job_ready_dispatch_wait_seconds')}
    require(abs(deltas['critical_execution_seconds'] + deltas['critical_ready_dispatch_wait_seconds']
                - deltas['elapsed_seconds']) <= 0.000001, 'delta components do not reconcile')
    branches = branch_comparisons(baseline, candidate)
    assembly = assembly_comparison(baseline, candidate)
    require(all(file_info(getattr(args, name)) == proof for name, proof in inputs.items()),
            'timing evidence input changed while being read')
    require(file_info(Path(__file__)) == analyzer_input, 'analyzer script changed while timing evidence was read')
    return {'schema': 3, 'status': 'PASS', 'repository': args.repository,
            'input_files': {name: {'path': str(getattr(args, name).resolve()), **proof}
                            for name, proof in inputs.items()},
            'analyzer_file': {'path': str(Path(__file__).resolve()), **analyzer_input},
            'workflow_logical_dependencies': {name: ([body['needs']] if isinstance(body.get('needs'), str)
                                                    else body.get('needs', []))
                                              for name, body in document['jobs'].items()},
            'workflow_physical_dependencies': graph,
            'topology': {'baseline_actual_jobs': 10, 'candidate_actual_jobs': 9,
                         'baseline_physical_jobs': sorted(PR81_PHYSICAL_JOBS),
                         'candidate_physical_jobs': sorted(PHYSICAL_JOBS),
                         'assembly_location': 'full-source job'},
            'method': 'Use final successful API run/job records for one exact head and attempt. Expand dependencies from the supplied workflow YAML. At each join follow the latest-finishing declared dependency (ties use job-name order). Candidate full-source completion must equal the maximum completed_at of all nine required jobs; PR81 retains its original ten-job topology. Critical execution plus ready/dispatch gaps must exactly account for workflow-start-to-completion elapsed. Trigger-to-completion is separately retained without replacing created_at with run_started_at.',
            'scope': 'Timing only. Input file hashes bind the evidence consumed; the caller independently establishes that the workflow file is the tested checkout and validates catalog/publication proofs. Ready/dispatch gaps are derived dependency-to-start intervals, not direct internal scheduler metrics. Internal cold-artifact waits remain inside seed execution. Aggregate job times overlap and are not wall-clock duration.',
            'caveat': 'One hosted run per revision, on different runners and scheduling. Observed changes do not isolate scheduling or execution causes. API timestamps have one-second resolution. The rejected local overlap experiment is a different candidate and is not performance evidence for this workflow-only assembly consolidation.',
            'baseline_label': 'PR81 batched seed', 'baseline': baseline, 'candidate': candidate,
            'delta_seconds': deltas,
            'elapsed_improvement_percent': 100 * (1 - candidate['elapsed_seconds'] / baseline['elapsed_seconds']),
            'reference_pr78': {**{key: old_reference[key] for key in ('run_id', 'head_sha', 'attempt', 'elapsed_seconds', 'run_started_at', 'last_job_completed_at')},
                               'candidate_elapsed_delta_seconds': candidate['elapsed_seconds'] - old_reference['elapsed_seconds']},
            'critical_step_categories': {label: totals(jobs) for label, jobs in critical.items()},
            'branch_step_comparisons': branches,
            'assembly_consolidation_comparison': assembly}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('run', 'jobs', 'workflow', 'pr81-timing', 'pr78-timing', 'output'):
        parser.add_argument('--' + name, required=True, type=Path)
    parser.add_argument('--repository', default=REPOSITORY)
    parser.add_argument('--run-id', required=True, type=int)
    parser.add_argument('--run-attempt', required=True, type=int)
    parser.add_argument('--head', required=True)
    args = parser.parse_args()
    require(args.run_id > 0 and args.run_attempt > 0 and re.fullmatch('[a-f0-9]{40}', args.head), 'invalid expected run identity')
    require(re.fullmatch('[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', args.repository), 'invalid repository')
    require(not args.output.exists() and not args.output.is_symlink(), 'output already exists')
    report = report_for(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    print(json.dumps({'status': 'PASS', 'run_id': args.run_id, 'output': str(args.output),
                      **{key: report['candidate'][key] for key in ('elapsed_seconds', 'critical_path', 'critical_execution_seconds', 'critical_ready_dispatch_wait_seconds')},
                      'delta_seconds': report['delta_seconds']}, indent=2))


if __name__ == '__main__':
    main()
