#!/usr/bin/env python3
"""Supplement content acceptance with the exact inline-assembly Actions gate.

Reads preserved API/workflow/acceptance evidence only. No GitHub requests,
builds, catalog-body verification or publication are performed here.
"""
import argparse
import datetime as dt
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys

import yaml

sys.dont_write_bytecode = True
JOBS = {'route', 'cold', 'seed', 'quality', 'db-cache', 'json-cache (json-warm)',
        'json-cache (json-recovery)', 'browser', 'full-source'}
SCENARIOS = ['baseline', 'candidate', 'db-seed', 'db-warm', 'db-partial',
             'json-seed', 'json-warm', 'json-missing', 'json-corrupt']
ASSEMBLY = 'Require all nine complete and equivalent scenarios'
RESTORE = 'Restore the fully accepted candidate'
PREPARE = 'Prepare a publication-eligible catalog only after every full gate'
WORKFLOW = '.github/workflows/data-build-performance.yml'
GATE = "success() && needs.route.outputs.full == 'true' && steps.assemble.outcome == 'success'"
UPLOAD_GATE = "success() && steps.assemble.outcome == 'success' && steps.publish.outputs.eligible == 'true'"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def exact(left, right):
    def encode(value):
        return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return encode(left) == encode(right)


def read_file(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 8 * 1024 * 1024,
            'invalid input file: ' + str(path))
    return path.read_bytes()


def proof(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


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


def stamp(value):
    require(isinstance(value, str), 'missing timestamp')
    result = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    require(result.utcoffset() == dt.timedelta(0), 'timestamp must include UTC')
    return result


def step_times(job):
    previous_number, previous_end = 0, stamp(job['started_at'])
    result = {}
    require(previous_end <= stamp(job['completed_at']), 'job ends before it starts')
    for step in job['steps']:
        number = step.get('number')
        require(type(number) is int and number > previous_number and step.get('status') == 'completed',
                'invalid API step order/status: ' + job['name'])
        require(step.get('conclusion') in ('success', 'skipped'), 'unsuccessful API step: ' + step['name'])
        start, end = step.get('started_at'), step.get('completed_at')
        if start is None or end is None:
            require(start is None and end is None and step['conclusion'] == 'skipped', 'missing active step time')
        else:
            require(previous_end <= stamp(start) <= stamp(end) <= stamp(job['completed_at']),
                    'step time escaped its job or preceding step: ' + step['name'])
            previous_end = stamp(end)
        previous_number = number
        result[number] = step
    return result


def workflow_gate(document, final_job):
    definitions = document['jobs']
    require(set(definitions) == (JOBS - {'json-cache (json-warm)', 'json-cache (json-recovery)'}) | {'json-cache'},
            'workflow does not declare the inline nine-job topology')
    require(definitions['json-cache']['strategy']['matrix'] == {'stage': ['json-warm', 'json-recovery']},
            'unexpected JSON branch matrix')
    final = definitions['full-source']
    require(final.get('if') == 'always()' and set(final['needs']) ==
            {'route', 'cold', 'seed', 'quality', 'db-cache', 'json-cache', 'browser'},
            'full-source lost its always-running complete dependency gate')
    declared = final['steps']
    api = step_times(final_job)
    selected = {}
    for index, step in enumerate(declared):
        expected_name = step.get('name') or ('Run ' + step['uses'] if 'uses' in step
                                            else 'Run ' + step['run'].strip().splitlines()[0])
        # Actions numbers Set up job as 1, then the declared primary steps.
        # Explicit positions distinguish publication upload from report upload.
        actual = api.get(index + 2)
        require(actual is not None and actual['name'] == expected_name,
                'API primary step does not match the preserved workflow: ' + expected_name)
        key = None
        if step.get('id') == 'assemble':
            require(expected_name == ASSEMBLY and step.get('if') == "success() && needs.route.outputs.full == 'true'"
                    and 'python benchmarks/data-build-performance.py --stage assemble ' in step.get('run', ''),
                    'assembly declaration differs')
            key = 'assembly'
        elif expected_name == RESTORE:
            key = 'restore'
        elif expected_name == PREPARE:
            require(step.get('id') == 'publish', 'publication preparation lost its output identity')
            key = 'prepare'
        elif step.get('uses') == 'actions/download-artifact@v4' and step.get('with', {}).get('name') == \
                'ci-catalog-input-${{ github.run_id }}-${{ github.run_attempt }}':
            key = 'catalog_download'
        elif step.get('uses') == 'actions/upload-artifact@v4' and step.get('with', {}).get('name') == \
                '${{ steps.publish.outputs.artifact }}':
            key = 'catalog_upload'
        if key is not None:
            require(key not in selected and 'continue-on-error' not in step, 'ambiguous or nonfatal publication gate')
            if key != 'assembly':
                require(step.get('if') == (UPLOAD_GATE if key == 'catalog_upload' else GATE),
                        'publication is not explicitly guarded by successful assembly: ' + key)
            require(actual['conclusion'] == 'success' or
                    (key == 'catalog_upload' and actual['conclusion'] == 'skipped'),
                    'required assembly/publication step did not succeed: ' + key)
            selected[key] = {**actual, 'workflow_if': step['if']}
    order = ['assembly', 'catalog_download', 'restore', 'prepare', 'catalog_upload']
    require(set(selected) == set(order), 'missing inline assembly/publication declaration')
    for before, after in zip(order, order[1:]):
        left, right = selected[before], selected[after]
        require(left['number'] < right['number'], 'publication preceded its gate')
        if right['conclusion'] != 'skipped':
            require(stamp(left['completed_at']) <= stamp(right['started_at']), 'publication time preceded its gate')
    return selected


def verify(args):
    require(args.run_id > 0 and args.run_attempt > 0
            and all(re.fullmatch('[a-f0-9]{40}', value) for value in
                    (args.base, args.head, args.tested_merge, args.tested_tree)),
            'invalid expected execution identity')
    require(re.fullmatch('[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', args.repository), 'invalid repository')
    paths = {name: getattr(args, name) for name in ('run', 'jobs', 'base_acceptance', 'batched_acceptance',
                                                  'workflow', 'base_verifier', 'batched_verifier', 'tested_merge_api')}
    paths['catalog_reuse'] = args.repo_root / 'ci/catalog_reuse.py'
    raw = {name: read_file(path) for name, path in paths.items()}
    for label, relative in (('workflow', WORKFLOW), ('catalog_reuse', 'ci/catalog_reuse.py')):
        committed = subprocess.check_output(['git', '-C', str(args.repo_root), 'show', args.head + ':' + relative])
        require(raw[label] == committed, 'checked code differs from the requested head: ' + label)
    spec = importlib.util.spec_from_file_location('inline_gate_catalog_reuse', paths['catalog_reuse'])
    reuse = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reuse)
    merge = reuse.strict_json(raw['tested_merge_api'])
    require(merge.get('sha') == args.tested_merge and merge.get('tree', {}).get('sha') == args.tested_tree
            and merge.get('url') == f'https://api.github.com/repos/{args.repository}/git/commits/{args.tested_merge}'
            and [parent.get('sha') for parent in merge.get('parents', [])] == [args.base, args.head],
            'tested merge API commit/tree/ordered parents differ')
    head_tree = subprocess.check_output(['git', '-C', str(args.repo_root), 'rev-parse', args.head + '^{tree}'],
                                        text=True).strip()
    require(head_tree == args.tested_tree, 'head-bound workflow/gate files are not in the expected tested tree')
    run, jobs, accepted, supplement = [reuse.strict_json(raw[name]) for name in
                                       ('run', 'jobs', 'base_acceptance', 'batched_acceptance')]
    reuse.validate_run(run, args.repository, 'publish')
    require(exact({key: run[key] for key in ('id', 'run_attempt', 'head_sha')},
                  {'id': args.run_id, 'run_attempt': args.run_attempt, 'head_sha': args.head}), 'wrong API run identity')
    require(jobs.get('total_count') == 9 and len(jobs.get('jobs', [])) == 9
            and {job.get('name') for job in jobs['jobs']} == JOBS, 'expected exactly nine physical jobs')
    reuse.validate_jobs(jobs, run)
    by_name = {job['name']: job for job in jobs['jobs']}
    identifiers = [job.get('id') for job in jobs['jobs']]
    require(all(type(value) is int and value > 0 for value in identifiers)
            and len(set(identifiers)) == 9, 'invalid or duplicate job ID')
    for job in jobs['jobs']:
        require(job.get('run_url') == f'https://api.github.com/repos/{args.repository}/actions/runs/{args.run_id}',
                'job URL belongs to another repository/run')
        require(stamp(run['run_started_at']) <= stamp(job['started_at']), 'job began before this attempt')
        step_times(job)
    require(stamp(by_name['full-source']['completed_at']) == max(stamp(job['completed_at']) for job in jobs['jobs']),
            'full-source is not the terminal job')
    document = yaml.load(raw['workflow'], Loader=WorkflowLoader)
    require(document['name'] == run['name'], 'workflow/API names differ')
    gate = workflow_gate(document, by_name['full-source'])
    for name, job in by_name.items():
        definition = document['jobs'][name.split(' (', 1)[0]]
        require('name' not in definition, 'unexpected custom API job name')
        needs = definition.get('needs', [])
        if isinstance(needs, str):
            needs = [needs]
        for need in needs:
            parents = [row for parent, row in by_name.items() if parent == need or parent.startswith(need + ' (')]
            require(parents and all(stamp(parent['completed_at']) <= stamp(job['started_at']) for parent in parents),
                    'job started before its declared dependencies completed: ' + name)
    identity = {'run_id': args.run_id, 'run_attempt': args.run_attempt,
                'head_sha': args.head, 'tested_merge_sha': args.tested_merge}
    for receipt, schema in ((accepted, 2), (supplement, 1)):
        require(type(receipt.get('schema')) is int and receipt['schema'] == schema
                and receipt.get('status') == 'PASS' and exact({key: receipt[key] for key in identity}, identity),
                'content acceptance did not pass for this exact execution')
        require(exact(receipt.get('validated_scenarios'), SCENARIOS)
                and type(receipt.get('validated_candidate_independent_audits')) is int
                and receipt['validated_candidate_independent_audits'] == 8, 'content acceptance coverage differs')
    execution_id = f'{args.run_id}-{args.run_attempt}-{args.tested_merge}'
    require(accepted['execution']['id'] == execution_id and accepted['context']['execution_id'] == execution_id,
            'content execution binding differs')
    require(accepted['artifact_name'] == 'production-build-comparison'
            and type(accepted['artifact_id']) is int and accepted['artifact_id'] > 0
            and supplement['artifact_id'] == accepted['artifact_id']
            and exact(supplement['archive'], accepted['archive']), 'content receipts refer to different artifacts')
    require(supplement['kind'] == 'batched-seed-hosted-supplement' and supplement['repository'] == args.repository
            and supplement['complete_candidate_proof_equal'] is True and supplement['manifest_fields_allowed_to_change'] == [],
            'unchanged-content supplement did not pass')
    require(exact(supplement['base_acceptance_receipt'], proof(raw['base_acceptance']))
            and exact(accepted['verifier'], proof(raw['base_verifier']))
            and exact(supplement['base_verifier'], proof(raw['base_verifier']))
            and exact(supplement['verifier'], proof(raw['batched_verifier'])), 'acceptance/verifier file binding differs')
    require(exact(supplement['authenticated_report_members']['full-build.json'], accepted['report_file'])
            and supplement['candidate_proof_sha256'] == accepted['scenario_proof_sha256']['candidate']
            and supplement['catalog_version'] == accepted['new_version'], 'accepted report/proof/version differs')
    require(all(read_file(path) == raw[name] for name, path in paths.items()), 'an input changed during verification')
    return {'schema': 1, 'kind': 'inline-assembly-hosted-gate', 'status': 'PASS',
            'repository': args.repository, **identity, 'base_sha': args.base, 'expected_tested_tree': args.tested_tree,
            'tested_merge_api_tree_and_ordered_parents_verified': True,
            'execution_id': execution_id, 'artifact_id': accepted['artifact_id'], 'archive': accepted['archive'],
            'input_files': {name: proof(value) for name, value in raw.items()}, 'verifier': proof(read_file(Path(__file__))),
            'physical_jobs': sorted(JOBS), 'job_ids': {name: job['id'] for name, job in by_name.items()},
            'inline_assembly_and_publication_steps': gate,
            'catalog_artifact_upload_step_succeeded': gate['catalog_upload']['conclusion'] == 'success',
            'catalog_version': supplement['catalog_version'], 'candidate_proof_sha256': supplement['candidate_proof_sha256'],
            'scope': 'Validated preserved final API run/jobs, exact nine-job success via the head-bound repository gate, API numeric/time step order and the unique successful inline assembly before candidate restore/preparation/conditional upload. Bound two successful content acceptance receipts and their verifier files; did not rerun content audits or read catalog bodies. Verified the preserved tested-merge API commit/tree/ordered parents and equality of that tree with the locally available head tree containing the checked workflow/gate code. Current PR/main state, publication artifact bytes, freshness and Pages deployment remain separate verification.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('run', 'jobs', 'base-acceptance', 'batched-acceptance', 'workflow', 'base-verifier',
                 'batched-verifier', 'tested-merge-api', 'repo-root', 'receipt'):
        parser.add_argument('--' + name, type=Path, required=True)
    for name in ('repository', 'base', 'head', 'tested-merge', 'tested-tree'):
        parser.add_argument('--' + name, required=True)
    parser.add_argument('--run-id', type=int, required=True)
    parser.add_argument('--run-attempt', type=int, required=True)
    args = parser.parse_args()
    require(not args.receipt.exists() and not args.receipt.is_symlink(), 'receipt already exists')
    result = verify(args)
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    with args.receipt.open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n')
    print(json.dumps({'status': 'PASS', 'run_id': args.run_id, 'receipt': str(args.receipt),
                      'assembly_step_number': result['inline_assembly_and_publication_steps']['assembly']['number'],
                      'catalog_artifact_upload_step_succeeded': result['catalog_artifact_upload_step_succeeded']}))


if __name__ == '__main__':
    main()
