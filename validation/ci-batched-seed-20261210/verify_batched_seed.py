"""Supplement the full hosted proof with this round's unchanged-content contract.

The base verifier authenticates the report and validates all nine scenarios.
This tool binds the particular report files it reads back to that accepted ZIP,
requires the unchanged PR79 production result, and checks the concurrent cold
artifact receipt. It does not infer physical job success from report contents.
"""

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import stat
import zipfile


PREVIOUS_EXECUTION = '48538855217-1-230f1245a503e3686b1162c2ed5862fe8fca8d6b'
EXPECTED_VERSION = 'f48927e913e1f8181703'
EXPECTED_CANDIDATE_PROOF = 'a9df7eea0412eb8eee7a0ae2a9f380dacdf6062b1e42fe867f32d7bb84b1bbf5'
EXPECTED_MANIFEST_SHA = 'fd3f497db158713593b5830dbe8f02d5918a8f20332c9e15a47c42481ecdc19c'
SCENARIOS = ('baseline', 'candidate', 'db-seed', 'db-warm', 'db-partial',
             'json-seed', 'json-warm', 'json-missing', 'json-corrupt')
CONTEXT_FIELDS = {'execution_id', 'candidate_producer', 'baseline_producer',
                  'baseline_commit', 'created', 'sources', 'tomoshi_sha256',
                  'code', 'runtime', 'audit_workers'}
REPORT_MEMBERS = ('full-build.json', 'full-build-scenarios.json',
                  'full-build-evidence.json', 'cold.json',
                  'seed-join/cold-artifact.json')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_verifier(path):
    require(path.is_file() and not path.is_symlink(), 'invalid base verifier file')
    spec = importlib.util.spec_from_file_location('batched_seed_base_verifier', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def bind_archive(base, archive, accepted_proof, report_dir):
    require(base.exact(base.file_proof(archive), accepted_proof),
            'archive differs from the base acceptance receipt')
    result = {}
    with zipfile.ZipFile(archive) as source:
        entries = {}
        infos = source.infolist()
        require(sum(info.file_size for info in infos) < 256 * 1024 * 1024,
                'accepted report exceeds expanded size budget')
        for info in infos:
            name = base.safe_path(info.filename, directory=info.is_dir()).as_posix()
            require(name not in entries, 'duplicate normalized archive member')
            require(stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG, stat.S_IFDIR),
                    'nonregular accepted archive member')
            entries[name] = info
        for name in REPORT_MEMBERS:
            require(name in entries and not entries[name].is_dir(),
                    'missing required accepted archive member: ' + name)
            proof = base.file_proof(report_dir / name)
            digest = hashlib.sha256()
            size = 0
            with source.open(entries[name]) as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b''):
                    digest.update(block)
                    size += len(block)
            require(base.exact(proof, {'bytes': size, 'sha256': digest.hexdigest()}),
                    'report file differs from accepted ZIP: ' + name)
            result[name] = proof
    return result


def bound_cold(base, directory, report, expected_execution):
    path = directory / 'cold.json'
    proof = base.file_proof(path)
    require(proof['sha256'] == report['execution']['stage_inputs']['cold'],
            'cold file differs from report stage binding')
    value = base.load(path)
    require(type(value.get('schema')) is int and value['schema'] == 3
            and value.get('kind') == 'cold-pair'
            and set(value.get('runs', {})) == {'baseline', 'candidate'},
            'invalid bound cold result')
    context = value['context']
    require(isinstance(context, dict) and set(context) == CONTEXT_FIELDS
            and context['execution_id'] == expected_execution,
            'cold execution context differs')
    return value, proof


def check_helper(base, directory, args, cold_proof):
    path = directory / 'seed-join/cold-artifact.json'
    value = base.load(path)
    fields = {'artifact_id', 'name', 'zip_sha256', 'zip_bytes', 'members',
              'repository', 'run_id', 'run_attempt', 'head_sha', 'producer_job'}
    require(isinstance(value, dict) and set(value) == fields, 'invalid cold helper receipt schema')
    identity = {'repository': args.repository, 'run_id': args.run_id,
                'run_attempt': args.run_attempt, 'head_sha': args.head,
                'producer_job': 'cold',
                'name': f'ci-cold-result-{args.run_id}-{args.run_attempt}'}
    require(base.exact({key: value[key] for key in identity}, identity),
            'cold helper identity differs from the accepted execution')
    require(type(value['artifact_id']) is int and value['artifact_id'] > 0
            and type(value['zip_bytes']) is int and 0 < value['zip_bytes'] <= 64 * 1024 * 1024
            and isinstance(value['zip_sha256'], str)
            and re.fullmatch('[a-f0-9]{64}', value['zip_sha256']),
            'invalid cold helper artifact identity')
    require(base.exact(value['members'], {'cold.json': cold_proof}),
            'cold helper member differs from the fully validated cold stage')
    return value


def verify(args):
    require(type(args.run_id) is int and args.run_id > 0
            and type(args.run_attempt) is int and args.run_attempt > 0
            and re.fullmatch('[a-f0-9]{40}', args.head)
            and re.fullmatch('[a-f0-9]{40}', args.tested_merge)
            and re.fullmatch('[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', args.repository),
            'invalid requested execution identity')
    require(re.fullmatch('[a-f0-9]{20}', args.expected_version)
            and re.fullmatch('[a-f0-9]{64}', args.expected_candidate_proof_sha256)
            and re.fullmatch('[a-f0-9]{64}', args.expected_manifest_sha256),
            'invalid expected content identity')
    require(not args.receipt.exists() and not args.receipt.is_symlink(),
            'supplement receipt already exists')
    base = load_verifier(args.base_verifier)
    acceptance_proof = base.file_proof(args.acceptance_receipt)
    accepted = base.load(args.acceptance_receipt)
    require(isinstance(accepted, dict) and type(accepted.get('schema')) is int
            and accepted['schema'] == 2 and accepted.get('status') == 'PASS',
            'base full hosted verification did not pass')
    identity = {'run_id': args.run_id, 'run_attempt': args.run_attempt,
                'head_sha': args.head, 'tested_merge_sha': args.tested_merge}
    require(base.exact({key: accepted[key] for key in identity}, identity),
            'base acceptance execution identity differs')
    require(accepted.get('artifact_name') == 'production-build-comparison'
            and type(accepted.get('artifact_id')) is int and accepted['artifact_id'] > 0,
            'base acceptance artifact identity differs')
    require(base.exact(accepted['verifier'], base.file_proof(args.base_verifier)),
            'base receipt was produced by a different verifier')
    require(base.exact(accepted['validated_scenarios'], list(SCENARIOS))
            and type(accepted['validated_candidate_independent_audits']) is int
            and accepted['validated_candidate_independent_audits'] == 8,
            'base acceptance did not cover all nine scenarios and eight candidate audits')
    archive_members = bind_archive(base, args.archive, accepted['archive'], args.report_dir)
    require(base.exact(accepted['report_file'], archive_members['full-build.json']),
            'base acceptance report differs from the authenticated directory')

    current_report = base.load(args.report_dir / 'full-build.json')
    current_scenarios, current_digests = base.bound_evidence(args.report_dir, current_report)
    require(base.exact(accepted['scenario_proof_sha256'], current_digests)
            and base.exact(accepted['execution'], current_report['execution']),
            'base acceptance scenarios or execution differ from authenticated report')
    execution = f'{args.run_id}-{args.run_attempt}-{args.tested_merge}'
    require(current_report['execution']['id'] == execution, 'report execution identity differs')
    current_cold, current_cold_proof = bound_cold(base, args.report_dir, current_report, execution)
    current_context = current_cold['context']
    require(base.exact(accepted['context'], current_context), 'base acceptance cold context differs')
    for name in ('baseline', 'candidate'):
        require(base.exact(current_cold['runs'][name]['evidence'], current_scenarios[name]),
                'current cold proof differs from full scenario proof: ' + name)

    previous_report = base.load(args.previous_dir / 'full-build.json')
    previous_scenarios, previous_digests = base.bound_evidence(args.previous_dir, previous_report)
    require(previous_report['execution']['id'] == args.expected_previous_execution_id,
            'unexpected previous accepted execution')
    previous_receipt = {
        'execution_id': previous_report['execution']['id'],
        'report_file': base.file_proof(args.previous_dir / 'full-build.json'),
        'scenario_file': base.file_proof(args.previous_dir / 'full-build-scenarios.json'),
        'candidate_proof_sha256': previous_digests['candidate'],
    }
    require(base.exact(accepted['previous_report'], previous_receipt),
            'base acceptance used a different previous report')
    previous_cold, _ = bound_cold(base, args.previous_dir, previous_report,
                                 args.expected_previous_execution_id)
    previous_context = previous_cold['context']
    for name in ('baseline', 'candidate'):
        require(base.exact(previous_cold['runs'][name]['evidence'], previous_scenarios[name]),
                'previous cold proof differs from full scenario proof: ' + name)
    unchanged_context = sorted(CONTEXT_FIELDS - {'execution_id', 'runtime'})
    require(base.exact({key: current_context[key] for key in unchanged_context},
                       {key: previous_context[key] for key in unchanged_context}),
            'code, original sources, producer or audit configuration changed')

    candidate, previous = current_scenarios['candidate'], previous_scenarios['candidate']
    require(current_digests['candidate'] == previous_digests['candidate']
            == args.expected_candidate_proof_sha256 and base.exact(candidate, previous),
            'complete candidate proof changed')
    require(base.exact(current_scenarios['baseline'], previous_scenarios['baseline']),
            'unchanged historical baseline proof changed')
    require(candidate['public_manifest']['version'] == args.expected_version
            and accepted['new_version'] == accepted['previous_version'] == args.expected_version,
            'catalog version changed')
    manifest_proof = candidate['public_files']['manifest.json']
    require(manifest_proof['sha256'] == args.expected_manifest_sha256,
            'root manifest bytes changed')
    # This equality includes version-prefixed paths and the root manifest; the
    # base verifier's version normalization is deliberately not used here.
    require(base.exact(candidate['public_files'], previous['public_files'])
            and base.exact(candidate['public_manifest'], previous['public_manifest']),
            'public files or manifest changed')
    require(base.exact(current_report['runs']['candidate']['public_summary'],
                       previous_report['runs']['candidate']['public_summary']),
            'public catalog summary changed')
    helper = check_helper(base, args.report_dir, args, current_cold_proof)
    body = base.normalize_files(candidate)
    public_files = candidate['public_files']
    result = {
        'schema': 1, 'kind': 'batched-seed-hosted-supplement', 'status': 'PASS',
        **identity, 'repository': args.repository,
        'artifact_id': accepted['artifact_id'], 'archive': accepted['archive'],
        'base_acceptance_receipt': acceptance_proof,
        'base_verifier': base.file_proof(args.base_verifier), 'verifier': base.file_proof(__file__),
        'authenticated_report_members': archive_members,
        'previous_report': previous_receipt,
        'unchanged_context_fields': unchanged_context,
        'candidate_producer': current_context['candidate_producer'],
        'baseline_producer': current_context['baseline_producer'],
        'runtime_equal': base.exact(current_context['runtime'], previous_context['runtime']),
        'runtime': {'current': current_context['runtime'], 'previous': previous_context['runtime']},
        'validated_scenarios': list(SCENARIOS), 'validated_candidate_independent_audits': 8,
        'candidate_proof_sha256': current_digests['candidate'],
        'baseline_proof_sha256': current_digests['baseline'],
        'complete_candidate_proof_equal': True, 'catalog_version': args.expected_version,
        'manifest_fields_allowed_to_change': [], 'manifest': manifest_proof,
        'unchanged_public_files_including_manifest': len(public_files),
        'unchanged_public_bytes_including_manifest': sum(proof['bytes'] for proof in public_files.values()),
        'unchanged_public_body_files': len(body),
        'unchanged_public_body_bytes': sum(proof['bytes'] for proof in body.values()),
        'cold_helper_receipt': helper,
        'scope': (
            'Supplements a successful exact-run base verification; rehashes its accepted report ZIP and '
            'binds each current report file read here to its original ZIP member. Rechecks unchanged '
            'production/benchmark/source identities, all nine digest-bound scenario proofs, the complete '
            'candidate and historical baseline proofs against the previous accepted run, exact catalog '
            'version and root manifest file proof, and the concurrent cold helper receipt against the '
            'validated cold.json bytes. Runtime differences are recorded without relaxing content equality. '
            'Public file equality is equality of complete independently audited SHA/length inventories; '
            'catalog body files, catalog-integrity.json itself, and the original cold artifact ZIP were '
            'not downloaded or reread by this tool. Ten physical job successes, seed step ordering, '
            'workflow elapsed time, PR merge identity and deployment require separate API/step evidence.'
        ),
    }
    require(base.exact(base.file_proof(args.acceptance_receipt), acceptance_proof),
            'base acceptance receipt changed during verification')
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    with args.receipt.open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + '\n')
    print(json.dumps({key: result[key] for key in (
        'status', 'run_id', 'run_attempt', 'artifact_id', 'candidate_proof_sha256',
        'catalog_version', 'unchanged_public_files_including_manifest', 'runtime_equal')},
        ensure_ascii=False))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('archive', 'report-dir', 'previous-dir', 'acceptance-receipt', 'receipt'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--base-verifier', type=Path, required=True)
    parser.add_argument('--repository', required=True)
    parser.add_argument('--run-id', type=int, required=True)
    parser.add_argument('--run-attempt', type=int, required=True)
    parser.add_argument('--head', required=True)
    parser.add_argument('--tested-merge', required=True)
    parser.add_argument('--expected-previous-execution-id', default=PREVIOUS_EXECUTION)
    parser.add_argument('--expected-version', default=EXPECTED_VERSION)
    parser.add_argument('--expected-candidate-proof-sha256', default=EXPECTED_CANDIDATE_PROOF)
    parser.add_argument('--expected-manifest-sha256', default=EXPECTED_MANIFEST_SHA)
    args = parser.parse_args()
    try:
        verify(args)
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as error:
        parser.exit(1, f'Batched seed supplement rejected: {error}\n')


if __name__ == '__main__':
    main()
