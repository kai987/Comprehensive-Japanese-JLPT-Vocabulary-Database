"""Offline promoted-catalog acceptance; no network, build, merge, or deployment.

Every current-run identity and evidence/output path is explicit. A previous
accepted receipt is pinned by both its raw SHA-256 and its artifact ID; its full
file inventory is checked before independently rehashing both catalog trees.
"""

import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REPOSITORY = 'kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database'
REPOSITORY_ID = 1486475376
PRODUCER = '8321a48bf10bdcbd0a621e1b94195e24e57812f1937e96ded2947bde93ca6d24'
WORKFLOW = '.github/workflows/data-build-performance.yml'
EXPECTED_JOBS = {
    'route', 'cold', 'db-seed', 'seed', 'quality', 'db-cache', 'json-seed',
    'json-cache (json-warm)', 'json-cache (json-recovery)', 'assemble', 'browser', 'full-source',
}
REQUIRED_GATE_JOBS = ['assemble', 'browser', 'cold', 'db-cache', 'db-seed',
                      'json-cache', 'json-seed', 'quality', 'route', 'seed']
RECORD_NAME, BUNDLE_NAME = 'catalog-reuse.json', 'catalog.tar.zst'


def require(value, message):
    if not value:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                      allow_nan=False).encode('utf-8')


def equal(left, right, message):
    require(canonical(left) == canonical(right), message)


def strict_json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, 'duplicate JSON key: ' + key)
            result[key] = value
        return result

    def invalid(value):
        raise ValueError('non-finite JSON value: ' + value)

    return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)


def read_json(path):
    require(stat.S_ISREG(path.lstat().st_mode), 'not a regular evidence file: ' + str(path))
    return strict_json(path.read_bytes())


def file_hash(path):
    require(stat.S_ISREG(path.lstat().st_mode), 'not a regular file: ' + str(path))
    digest, length = hashlib.sha256(), 0
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            length += len(block)
            digest.update(block)
    require(length == path.stat().st_size, 'file changed while hashing: ' + str(path))
    return {'bytes': length, 'sha256': digest.hexdigest()}


def directory_hashes(root):
    require(root.is_dir() and not root.is_symlink(), 'invalid catalog directory')
    result = {}
    for path in sorted(root.rglob('*')):
        mode = path.lstat().st_mode
        if stat.S_ISDIR(mode):
            continue
        require(stat.S_ISREG(mode), 'unsafe catalog entry: ' + str(path))
        result[path.relative_to(root).as_posix()] = file_hash(path)
    return result


def logged_objects(path):
    result = []
    for line in path.read_text(encoding='utf-8').splitlines():
        line = re.sub(r'^\d{4}-\d\d-\d\dT[0-9:.]+Z ', '', line)
        if line.startswith('{') and line.endswith('}'):
            try:
                result.append(strict_json(line))
            except (ValueError, json.JSONDecodeError):
                pass
    return result


def positive_int(value):
    parsed = int(value)
    if parsed <= 0:
        raise argparse.ArgumentTypeError('a positive integer is required')
    return parsed


def sha_argument(length):
    def parse(value):
        if re.fullmatch('[0-9a-f]{' + str(length) + '}', value) is None:
            raise argparse.ArgumentTypeError(f'an exact lowercase {length}-character SHA is required')
        return value
    return parse


def previous_acceptance(args):
    raw_identity = file_hash(args.previous_receipt)
    require(raw_identity['sha256'] == args.previous_receipt_sha256,
            'previous acceptance raw receipt SHA differs from the trusted input')
    previous_receipt = read_json(args.previous_receipt)
    require(previous_receipt.get('status') == 'PASS', 'previous acceptance receipt did not pass')
    if 'files' in previous_receipt:
        # Older accepted receipts embedded their complete inventory directly.
        require(args.previous_inventory is None, 'embedded previous inventory must not be overridden')
        artifact_id = previous_receipt.get('artifactId')
        inventory = previous_receipt['files']
        inventory_proof = None
    else:
        require(args.previous_inventory is not None, 'separate accepted previous inventory is required')
        artifact_id = previous_receipt.get('artifact', {}).get('id')
        comparison = previous_receipt.get('comparison', {})
        require(comparison.get('all_files_equal_previous') is True,
                'previous receipt lacks complete catalog comparison')
        require(comparison.get('inventory_file') == args.previous_inventory.name,
                'previous inventory filename differs from accepted receipt')
        inventory_proof = file_hash(args.previous_inventory)
        equal(inventory_proof, comparison.get('inventory'), 'accepted previous inventory raw bytes/SHA differ')
        inventory = read_json(args.previous_inventory)
    require(type(artifact_id) is int and artifact_id == args.previous_artifact_id,
            'unexpected previous acceptance artifact identity')
    require(isinstance(inventory, dict) and inventory, 'missing complete previous inventory')
    return previous_receipt, inventory, {'artifact_id': artifact_id, 'receipt': raw_identity,
                                        'inventory': inventory_proof}


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ('run-id', 'attempt', 'pull', 'previous-artifact-id'):
        parser.add_argument('--' + flag, type=positive_int, required=True)
    for flag in ('head', 'base', 'tested', 'tree'):
        parser.add_argument('--' + flag, type=sha_argument(40), required=True)
    parser.add_argument('--previous-receipt-sha256', type=sha_argument(64), required=True)
    parser.add_argument('--zip', type=Path, required=True)
    parser.add_argument('--metadata', type=Path, required=True)
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--jobs', type=Path, required=True)
    parser.add_argument('--full-source-log', type=Path, required=True)
    parser.add_argument('--tested-commit', type=Path, required=True,
                        help='original API metadata JSON for --tested SHA')
    parser.add_argument('--route-log', type=Path, required=True)
    parser.add_argument('--repo', type=Path, required=True)
    parser.add_argument('--previous', type=Path, required=True)
    parser.add_argument('--previous-receipt', type=Path, required=True)
    parser.add_argument('--previous-inventory', type=Path,
                        help='required when the pinned previous receipt uses a separate file inventory')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--receipt', type=Path, required=True)
    parser.add_argument('--inventory-output', type=Path, required=True)
    parser.add_argument('--validation-date', required=True)
    args = parser.parse_args(argv)
    inputs = {getattr(args, name).resolve() for name in
              ('zip', 'metadata', 'run', 'jobs', 'full_source_log', 'tested_commit', 'route_log', 'previous_receipt')}
    if args.previous_inventory is not None:
        inputs.add(args.previous_inventory.resolve())
    outputs = [args.output.resolve(), args.receipt.resolve(), args.inventory_output.resolve()]
    require(len(set(outputs)) == 3 and not (set(outputs) & inputs), 'output overlaps input or another output')
    for path in (args.receipt, args.inventory_output):
        require(not path.resolve().is_relative_to(args.output.resolve())
                and not path.resolve().is_relative_to(args.previous.resolve()),
                'receipt/inventory must be outside restored and previous catalogs')
        require(not path.exists() and not path.is_symlink(), 'refusing to overwrite evidence: ' + str(path))
    require(not args.output.resolve().is_relative_to(args.previous.resolve())
            and not args.previous.resolve().is_relative_to(args.output.resolve()), 'catalog directories overlap')
    return args


def main(argv=None):
    args = parse_args(argv)
    RUN_ID, ATTEMPT, PULL = args.run_id, args.attempt, args.pull
    HEAD, BASE, TESTED, TREE = args.head, args.base, args.tested, args.tree
    ARTIFACT_NAME = f'verified-public-catalog-{TREE}-{RUN_ID}-{ATTEMPT}'
    today = date.fromisoformat(args.validation_date)
    receipt = {'schema': 1, 'status': 'RUNNING', 'repository': REPOSITORY, 'pull_request': PULL,
               'run_id': RUN_ID, 'run_attempt': ATTEMPT, 'head_sha': HEAD,
               'tested_merge_commit': TESTED, 'tested_tree': TREE,
               'scope': 'PR reusable catalog artifact; not a deployment',
               'deployment_performed': False, 'live_http_checked': False}
    try:
        previous_receipt, previous_files, previous_identity = previous_acceptance(args)
        receipt['trusted_previous_acceptance'] = previous_identity
        # Use only the original transport/production validators, bound to both
        # the exact tested tree and its base. Local and remote commit IDs can differ
        # while the immutable tree is identical. Repository files are never changed.
        bound_code = {}
        for name in ('ci/catalog_transport.py', 'scripts/public_catalog.py',
                     'scripts/frozen_validation.py', 'ci/frozen-source-pair.json'):
            actual = (args.repo / name).read_bytes()
            tested_code = subprocess.run(['git', '-C', str(args.repo), 'show', TREE + ':' + name],
                                         check=True, capture_output=True).stdout
            base_code = subprocess.run(['git', '-C', str(args.repo), 'show', BASE + ':' + name],
                                       check=True, capture_output=True).stdout
            require(actual == tested_code == base_code, 'transport/source validator changed: ' + name)
            bound_code[name] = file_hash(args.repo / name)
        actual_tree = subprocess.run(['git', '-C', str(args.repo), 'rev-parse', TREE + '^{tree}'],
                                     check=True, capture_output=True, text=True).stdout.strip()
        require(actual_tree == TREE, 'local tested commit tree differs')
        sys.path.insert(0, str(args.repo))
        from ci import catalog_transport as transport
        from scripts import public_catalog as public
        from scripts.frozen_validation import load_lock, validate_manifest
        require(Path(transport.__file__).resolve() == (args.repo / 'ci/catalog_transport.py').resolve(),
                'wrong transport module imported')
        receipt['unchanged_validator_files'] = bound_code

        run, jobs = read_json(args.run), read_json(args.jobs)
        equal({key: run.get(key) for key in ('id', 'run_attempt', 'head_sha', 'path', 'event', 'status', 'conclusion')},
              {'id': RUN_ID, 'run_attempt': ATTEMPT, 'head_sha': HEAD, 'path': WORKFLOW,
               'event': 'pull_request', 'status': 'completed', 'conclusion': 'success'},
              'full run identity/status mismatch')
        for key in ('repository', 'head_repository'):
            require(run.get(key, {}).get('full_name') == REPOSITORY, 'run repository differs')
        require(any(pr.get('number') == PULL and pr.get('head', {}).get('sha') == HEAD
                    and pr.get('base', {}).get('sha') == BASE for pr in run.get('pull_requests', [])),
                'run is not associated with the expected PR head/base')
        require(type(jobs.get('total_count')) is int and jobs['total_count'] == len(jobs.get('jobs', [])) == 12,
                'missing or incomplete job metadata')
        require({job.get('name') for job in jobs['jobs']} == EXPECTED_JOBS, 'unexpected or duplicate jobs')
        for job in jobs['jobs']:
            equal({key: job.get(key) for key in ('run_id', 'run_attempt', 'head_sha', 'status', 'conclusion')},
                  {'run_id': RUN_ID, 'run_attempt': ATTEMPT, 'head_sha': HEAD,
                   'status': 'completed', 'conclusion': 'success'}, 'job failed or mixed: ' + job['name'])
        full_job = next(job for job in jobs['jobs'] if job['name'] == 'full-source')
        for step_name in ('Enforce every selected verification result', 'Restore the fully accepted candidate',
                          'Prepare a publication-eligible catalog only after every full gate'):
            selected = [step for step in full_job['steps'] if step['name'] == step_name]
            require(len(selected) == 1 and selected[0]['status'] == 'completed'
                    and selected[0]['conclusion'] == 'success', 'missing successful full gate step: ' + step_name)
        require(all(step['status'] == 'completed' and step['conclusion'] == 'success'
                    for step in full_job['steps']), 'full-source has an unsuccessful/skipped step')
        log_objects = logged_objects(args.full_source_log)
        gate = [row for row in log_objects if isinstance(row, dict) and 'required_jobs' in row]
        equal(gate, [{'passed': True, 'scope': 'full', 'full': True,
                      'required_jobs': REQUIRED_GATE_JOBS, 'skipped_jobs': []}], 'full gate log differs')
        require('PRODUCER: ' + PRODUCER in args.route_log.read_text(), 'route producer evidence differs')
        commit = read_json(args.tested_commit)
        require(commit.get('sha') == TESTED and commit.get('tree', {}).get('sha') == TREE,
                'API tested commit/tree differs')
        equal([parent.get('sha') for parent in commit.get('parents', [])], [BASE, HEAD],
              'tested commit is not the exact PR merge')
        receipt['full_gate'] = {'all_12_jobs_succeeded': True, 'no_full_source_steps_skipped': True,
                                'job_id': full_job['id'], 'log_result': gate[0]}

        metadata = read_json(args.metadata)
        if 'artifacts' in metadata:
            selected = [row for row in metadata['artifacts'] if row.get('name') == ARTIFACT_NAME]
            require(len(selected) == 1, 'missing or duplicate promoted artifact')
            metadata = selected[0]
        require(metadata.get('name') == ARTIFACT_NAME and metadata.get('expired') is False,
                'artifact name/availability differs')
        require(type(metadata.get('id')) is int and metadata['id'] > 0, 'invalid artifact ID')
        owner = metadata.get('workflow_run', {})
        equal({key: owner.get(key) for key in ('id', 'repository_id', 'head_repository_id', 'head_sha', 'head_branch')},
              {'id': RUN_ID, 'repository_id': REPOSITORY_ID, 'head_repository_id': REPOSITORY_ID,
               'head_sha': HEAD, 'head_branch': run['head_branch']}, 'artifact belongs to another run/head')
        outer = file_hash(args.zip)
        equal(outer['bytes'], metadata.get('size_in_bytes'), 'outer ZIP size differs from GitHub')
        require(metadata.get('digest') == 'sha256:' + outer['sha256'], 'outer ZIP SHA differs from GitHub')
        require(outer['bytes'] <= transport.MAX_ARCHIVE_BYTES + 2 * 1024 * 1024, 'oversized artifact ZIP')
        receipt['artifact'] = {'id': metadata['id'], 'name': ARTIFACT_NAME, **outer,
                               'github_digest_verified': True}
        require(not args.output.exists() and not args.output.is_symlink(), 'output catalog already exists')
        with tempfile.TemporaryDirectory(prefix=f'pr{PULL}-catalog-', dir=HERE) as temporary:
            temporary = Path(temporary)
            transport_directory = temporary / 'transport'
            transport_directory.mkdir()
            members = []
            with zipfile.ZipFile(args.zip) as archive:
                infos = archive.infolist()
                require(len(infos) == 2 and {info.filename for info in infos} == {BUNDLE_NAME, RECORD_NAME},
                        'unexpected or duplicate ZIP members')
                for info in infos:
                    require(info.orig_filename == info.filename and not info.is_dir()
                            and not info.flag_bits & 1 and stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG),
                            'unsafe ZIP member')
                    limit = 128 * 1024 if info.filename == RECORD_NAME else transport.MAX_ARCHIVE_BYTES
                    require(0 < info.file_size <= limit, 'ZIP member exceeds size limit')
                    destination = (temporary if info.filename == RECORD_NAME else transport_directory) / info.filename
                    with archive.open(info) as source, destination.open('xb') as output:
                        shutil.copyfileobj(source, output, 1024 * 1024)
                    require(destination.stat().st_size == info.file_size, 'truncated ZIP member')
                    members.append({'name': info.filename, **file_hash(destination), 'crc_verified': True})
            record_path = temporary / RECORD_NAME
            record = read_json(record_path)
            require(set(record) == {'schema', 'repository', 'workflow', 'runId', 'runAttempt', 'headSha',
                                    'testedCommit', 'testedTree', 'producer', 'sourceLock', 'bundle', 'catalog'},
                    'promotion record has unexpected fields')
            equal({key: record[key] for key in ('schema', 'repository', 'workflow', 'runId', 'runAttempt',
                                               'headSha', 'testedCommit', 'testedTree', 'producer')},
                  {'schema': 1, 'repository': REPOSITORY, 'workflow': WORKFLOW, 'runId': RUN_ID,
                   'runAttempt': ATTEMPT, 'headSha': HEAD, 'testedCommit': TESTED,
                   'testedTree': TREE, 'producer': PRODUCER}, 'promotion record identity differs')
            source_path = args.repo / 'ci/frozen-source-pair.json'
            source_identity = {**file_hash(source_path), 'value': load_lock(source_path, 'source-pair')}
            equal(record['sourceLock'], source_identity, 'promotion source identity differs')
            bundle = file_hash(transport_directory / BUNDLE_NAME)
            equal(record['bundle'], bundle, 'internal bundle bytes/SHA differ')
            publication = [row for row in log_objects if isinstance(row, dict) and 'eligible' in row]
            equal(publication, [{'artifact': ARTIFACT_NAME, 'bundle_sha256': bundle['sha256'], 'eligible': True}],
                  'actual promotion step did not accept this exact bundle')
            summary = transport.restore(transport_directory, args.output, PRODUCER,
                                        expected_sha=bundle['sha256'], today=today)
            manifest = read_json(args.output / 'manifest.json')
            for name in ('browseIndex', 'chineseIndex', 'japaneseIndex', 'japaneseLearning', 'pitchAccent'):
                equal(manifest.get(name), 1, 'catalog lacks complete layer: ' + name)
            validate_manifest(source_identity['value'], manifest)
            equal(record['catalog'], {'manifest': file_hash(args.output / 'manifest.json'),
                                      'inventory': file_hash(args.output / public.INVENTORY),
                                      'version': manifest['version'], 'snapshot': manifest['snapshot'],
                                      'created': manifest['created']}, 'catalog identity differs from promotion record')
            receipt.update(record=record, zip_members=members, restore=summary,
                           normal_freshness_validation_date=today.isoformat())

        # Re-read both real trees independently. The old receipt is also checked
        # so an altered previous directory cannot become an unexamined baseline.
        previous = directory_hashes(args.previous)
        equal(previous, previous_files, 'previous catalog no longer matches its accepted receipt')
        current = directory_hashes(args.output)
        if canonical(current) != canonical(previous):
            changed = sorted(key for key in current.keys() & previous.keys()
                             if canonical(current[key]) != canonical(previous[key]))
            receipt['differences'] = {'missing': sorted(previous.keys() - current.keys()),
                                      'extra': sorted(current.keys() - previous.keys()),
                                      'changed': {key: {'previous': previous[key], 'current': current[key]}
                                                  for key in changed}}
            raise ValueError('complete catalog differs from the previous accepted catalog')
        equal(summary, previous_receipt['restore'], 'restore summary differs from previous accepted catalog')
        require(len(current) == 3042 and sum(row['bytes'] for row in current.values()) == 558654128,
                'unexpected complete catalog dimensions')
        inventory_path = args.inventory_output
        inventory_path.write_bytes(canonical(current) + b'\n')
        receipt['comparison'] = {'all_files_equal_previous': True, 'files': len(current),
                                 'bytes': sum(row['bytes'] for row in current.values()),
                                 'comparison': 'exact path sets and independently computed bytes/SHA-256 for every file',
                                 'inventory_file': inventory_path.name, 'inventory': file_hash(inventory_path),
                                 'previous_receipt': file_hash(args.previous_receipt)}
        receipt['status'] = 'PASS'
    except BaseException as error:
        receipt.update(status='FAIL', error={'type': type(error).__name__, 'message': str(error)})
        raise
    finally:
        inputs = {key: getattr(args, key) for key in ('zip', 'metadata', 'run', 'jobs', 'full_source_log',
                                                     'tested_commit', 'route_log', 'previous_receipt')}
        if args.previous_inventory is not None:
            inputs['previous_inventory'] = args.previous_inventory
        receipt['evidence'] = {key: {'file': str(path), **file_hash(path)}
                               for key, path in inputs.items() if path.is_file() and not path.is_symlink()}
        receipt['verifier'] = file_hash(Path(__file__))
        args.receipt.write_text(json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2) + '\n',
                                encoding='utf-8')
    print(json.dumps({key: receipt[key] for key in ('status', 'scope', 'artifact', 'restore', 'comparison')},
                     ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
