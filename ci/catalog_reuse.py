"""Reuse complete, successful Actions catalogs without changing production trust.

``publish`` accepts a full-source PR artifact for this exact Git tree. ``test``
accepts a successful main Pages catalog with this producer as UI test input.
Both paths use normal freshness, reject source rollback, and delegate complete
catalog extraction/rehashing to catalog_transport. A miss leaves no catalog.
"""
import argparse
from datetime import date
import json
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ci import catalog_transport as transport
from scripts import public_catalog as pc
from scripts.frozen_validation import load_lock, validate_manifest as check_source_manifest

RECORD = 'catalog-reuse.json'
SOURCE_LOCK = ROOT / 'ci/frozen-source-pair.json'
BUILD_WORKFLOW = '.github/workflows/data-build-performance.yml'
PAGES_WORKFLOW = '.github/workflows/pages.yml'
MAX_RECORD_BYTES = 128 * 1024
MAX_JSON_BYTES = 2 * 1024 * 1024
MAX_ZIP_BYTES = transport.MAX_ARCHIVE_BYTES + MAX_RECORD_BYTES + 1024 * 1024
SHA = re.compile(r'[0-9a-f]{40}')
DIGEST = re.compile(r'[0-9a-f]{64}')
REPOSITORY = re.compile(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+')
CAPABILITIES = ('browseIndex', 'chineseIndex', 'japaneseIndex', 'japaneseLearning', 'pitchAccent', 'posMembershipIndex', 'learningIndex', 'chineseSearch', 'englishSearch')
FULL_SOURCE_JOBS = {'route', 'cold', 'seed', 'quality', 'db-cache',
                    'json-cache (json-warm)', 'json-cache (json-recovery)',
                    'browser', 'full-source'}
LEGACY_FULL_SOURCE_JOBS = FULL_SOURCE_JOBS | {'assemble'}
ASSEMBLY_STEP = 'Require all nine complete and equivalent scenarios'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def strict_json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, 'duplicate JSON key')
            result[key] = value
        return result

    def invalid(value):
        raise ValueError('non-finite JSON value: ' + value)

    return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)


def read_record(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= MAX_RECORD_BYTES,
            'invalid catalog reuse record')
    return strict_json(path.read_bytes())


def positive(value):
    return type(value) is int and value > 0


def mapping(value):
    return value if isinstance(value, dict) else {}


def sha(value, pattern=SHA):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def artifact_name(tree, run_id, attempt):
    return f'verified-public-catalog-{tree}-{run_id}-{attempt}'


def source_identity(path):
    lock = load_lock(path, 'source-pair')
    return {**pc.hash_file(Path(path)), 'value': lock}


def complete_layers(manifest):
    require(all(type(manifest.get(key)) is int and manifest[key] == 1 for key in CAPABILITIES),
            'catalog lacks a current public layer')


def source_date(manifest):
    require(isinstance(manifest, dict) and manifest.get('mode') == 'public' and
            sha(manifest.get('snapshot'), DIGEST), 'invalid live/source manifest identity')
    value = manifest.get('created')
    require(isinstance(value, str) and date.fromisoformat(value).isoformat() == value,
            'invalid source date')
    return date.fromisoformat(value)


def no_rollback(manifest, live):
    candidate_date, live_date = source_date(manifest), source_date(live)
    require(candidate_date >= live_date, 'candidate snapshot is older than live data')
    # A day does not establish ordering between distinct snapshots of that day.
    require(candidate_date > live_date or manifest['snapshot'] == live['snapshot'],
            'same-date candidate snapshot differs from live data')


def prepare(catalog, output, producer, *, source_lock, repository, run_id,
            run_attempt, head_sha, tested_commit, tested_tree, today=None):
    """Called only by the successful final full-source/browser gate, before upload.

    Old pinned regression data remains a valid test fixture but is ineligible
    for publication once production's ordinary freshness limit has passed.
    """
    catalog, output = Path(catalog), Path(output)
    require(REPOSITORY.fullmatch(repository) is not None and sha(producer, DIGEST) and
            positive(run_id) and positive(run_attempt) and
            all(sha(value) for value in (head_sha, tested_commit, tested_tree)),
            'invalid preparation identity')
    require(not output.exists() and not output.is_symlink(), 'preparation output already exists')
    inputs = source_identity(source_lock)
    # This first read establishes only source identity. Normal pack/check below
    # still performs the complete inventory check with no frozen age override.
    manifest = read_record(catalog / 'manifest.json')
    check_source_manifest(inputs['value'], manifest)
    complete_layers(manifest)
    age = ((today or date.today()) - source_date(manifest)).days
    if not -1 <= age <= pc.MAX_AGE_DAYS:
        return {'eligible': False, 'reason': 'regression source is outside production freshness'}
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='catalog-promote-', dir=output.parent) as tmp:
        staged = Path(tmp) / 'artifact'
        staged.mkdir()
        bundle = transport.pack(catalog, staged / transport.BUNDLE, producer, today)
        record = {
            'schema': 1, 'repository': repository, 'workflow': BUILD_WORKFLOW,
            'runId': run_id, 'runAttempt': run_attempt, 'headSha': head_sha,
            'testedCommit': tested_commit, 'testedTree': tested_tree, 'producer': producer,
            'sourceLock': inputs, 'bundle': bundle,
            'catalog': {'manifest': pc.hash_file(catalog / 'manifest.json'),
                        'inventory': pc.hash_file(catalog / pc.INVENTORY),
                        'version': manifest['version'], 'snapshot': manifest['snapshot'],
                        'created': manifest['created']},
        }
        (staged / RECORD).write_text(json.dumps(record, ensure_ascii=False, sort_keys=True) + '\n',
                                     encoding='utf-8')
        staged.rename(output)
    return {'eligible': True, 'artifact': artifact_name(tested_tree, run_id, run_attempt),
            'bundle_sha256': bundle['sha256']}


def validate_run(run, repository, mode):
    require(isinstance(run, dict) and positive(run.get('id')) and positive(run.get('run_attempt')),
            'invalid Actions run identity')
    require(mapping(run.get('repository')).get('full_name') == repository and
            mapping(run.get('head_repository')).get('full_name') == repository,
            'Actions run is not from this repository')
    require(run.get('status') == 'completed' and run.get('conclusion') == 'success',
            'Actions run has not succeeded')
    require(sha(run.get('head_sha')), 'invalid Actions head SHA')
    if mode == 'publish':
        require(run.get('path') == BUILD_WORKFLOW and run.get('event') == 'pull_request',
                'not the trusted full-source PR workflow')
    else:
        require(mode == 'test' and run.get('path') == PAGES_WORKFLOW and
                run.get('event') in ('push', 'schedule', 'workflow_dispatch') and
                run.get('head_branch') == 'main', 'not a successful main Pages workflow')


def validate_artifact(artifact, run, mode, tree):
    expected = (artifact_name(tree, run['id'], run['run_attempt']) if mode == 'publish'
                else f"public-catalog-{run['id']}-{run['run_attempt']}")
    require(isinstance(artifact, dict) and positive(artifact.get('id')) and
            artifact.get('name') == expected and artifact.get('expired') is False,
            'artifact name, attempt, or availability mismatch')
    require(positive(artifact.get('size_in_bytes')) and artifact['size_in_bytes'] <= MAX_ZIP_BYTES and
            isinstance(artifact.get('digest'), str) and
            re.fullmatch(r'sha256:[0-9a-f]{64}', artifact['digest']),
            'missing or invalid GitHub archive digest/size')
    owner = mapping(artifact.get('workflow_run'))
    require(positive(owner.get('id')) and owner.get('id') == run['id'] and owner.get('head_sha') == run['head_sha'] and
            owner.get('head_branch') == run.get('head_branch'), 'artifact/run head mismatch')


def validate_jobs(jobs, run):
    require(isinstance(jobs, dict) and isinstance(jobs.get('jobs'), list) and
            type(jobs.get('total_count')) is int and jobs['total_count'] == len(jobs['jobs']) <= 100,
            'incomplete run-attempt jobs metadata')
    require(all(isinstance(job, dict) and isinstance(job.get('name'), str)
                for job in jobs['jobs']), 'invalid full-source gate job metadata')
    names = [job['name'] for job in jobs['jobs']]
    actual = set(names)
    require(len(names) == len(actual) and actual in (FULL_SOURCE_JOBS, LEGACY_FULL_SOURCE_JOBS),
            'full-source gate job set is incomplete or unexpected')
    assembly_owner = 'full-source' if actual == FULL_SOURCE_JOBS else 'assemble'
    assembly = []
    for job in jobs['jobs']:
        require(positive(job.get('run_id')) and job['run_id'] == run['id'] and
                positive(job.get('run_attempt')) and job['run_attempt'] == run['run_attempt'] and
                sha(job.get('head_sha')) and job['head_sha'] == run['head_sha'] and
                job.get('status') == 'completed' and job.get('conclusion') == 'success',
                'required full-source gate did not succeed for this run/head/attempt: ' + job['name'])
        steps = job.get('steps')
        require(isinstance(steps, list) and all(isinstance(step, dict) and
                isinstance(step.get('name'), str) for step in steps),
                'invalid full-source assembly step metadata: ' + job['name'])
        assembly.extend((job['name'], step) for step in steps if step['name'] == ASSEMBLY_STEP)
    # A removed standalone job is not evidence that its work ran inline. The
    # attempt-scoped Jobs API supplies each step under its authenticated parent
    # job; it does not expose the YAML step id. Require exactly one successful
    # assembly in the selected topology, including when reading older runs.
    require(len(assembly) == 1 and assembly[0][0] == assembly_owner,
            'missing, duplicate or misplaced full-source assembly step')
    step = assembly[0][1]
    require(positive(step.get('number')) and step.get('status') == 'completed'
            and step.get('conclusion') == 'success', 'full-source assembly step did not succeed')


def matching_pulls(pulls, run, repository):
    # Completed run objects can have pull_requests=[] after merge. The separate
    # commits/{head}/pulls endpoint supplies the actual merged PR association.
    require(isinstance(pulls, list), 'missing API commit/PR associations')
    matching = []
    for pr in pulls:
        if not isinstance(pr, dict):
            continue
        head, base = mapping(pr.get('head')), mapping(pr.get('base'))
        if (pr.get('state') == 'closed' and isinstance(pr.get('merged_at'), str) and
                sha(pr.get('merge_commit_sha')) and head.get('sha') == run['head_sha'] and
                mapping(head.get('repo')).get('full_name') == repository and base.get('ref') == 'main' and
                mapping(base.get('repo')).get('full_name') == repository and sha(base.get('sha'))):
            matching.append(pr)
    require(matching, 'no merged same-repository main PR matches the Actions head')
    return matching


def extract_zip(archive, directory, names):
    """Unwrap only the tiny flat transport contract; transport owns tar safety."""
    with zipfile.ZipFile(archive) as source:
        members = source.infolist()
        require(len(members) == len(names) and {m.filename for m in members} == names,
                'unexpected or duplicate artifact ZIP members')
        for member in members:
            mode = member.external_attr >> 16
            limit = MAX_RECORD_BYTES if member.filename == RECORD else transport.MAX_ARCHIVE_BYTES
            require(not member.is_dir() and not member.flag_bits & 1 and
                    stat.S_IFMT(mode) in (0, stat.S_IFREG) and 0 < member.file_size <= limit,
                    'unsafe or oversized artifact ZIP member')
        directory.mkdir()
        for member in members:
            with source.open(member) as src, (directory / member.filename).open('xb') as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)


def validate_record(record, run, producer, repository, tree, source_lock, commit_lookup, pulls):
    require(isinstance(record, dict) and set(record) == {
        'schema', 'repository', 'workflow', 'runId', 'runAttempt', 'headSha',
        'testedCommit', 'testedTree', 'producer', 'sourceLock', 'bundle', 'catalog'},
        'invalid reuse record fields')
    require(type(record['schema']) is int and record['schema'] == 1 and
            record['repository'] == repository and record['workflow'] == BUILD_WORKFLOW and
            positive(record['runId']) and positive(record['runAttempt']) and
            record['runId'] == run['id'] and record['runAttempt'] == run['run_attempt'] and
            record['headSha'] == run['head_sha'] and record['testedTree'] == tree and
            record['producer'] == producer and sha(record['testedCommit']),
            'reuse record identity mismatch')
    require(record['sourceLock'] == source_identity(source_lock), 'source lock/input identity mismatch')
    commit = commit_lookup(record['testedCommit'])
    require(isinstance(commit, dict) and commit.get('sha') == record['testedCommit'] and
            mapping(commit.get('tree')).get('sha') == tree,
            'API commit/tree does not match tested tree')
    require(isinstance(commit.get('parents'), list), 'missing API commit parents')
    parents = [mapping(parent).get('sha') for parent in commit['parents']]
    require(len(parents) == 2 and parents[1] == run['head_sha'] and any(
        pr['base']['sha'] == parents[0] for pr in matching_pulls(pulls, run, repository)),
        'tested checkout is not this PR merge')


def restore_archive(archive, output, producer, *, repository, mode, tree, run, artifact,
                    live, source_lock=SOURCE_LOCK, commit_lookup=None, jobs=None,
                    pull_requests=None, today=None):
    """Strict local verifier; tests/experiments can supply captured API metadata.

    Supplying a local ZIP never relaxes any archive, run, source, or tree check.
    Network selection below supplies the same inputs directly from GitHub APIs.
    """
    archive, output = Path(archive), Path(output)
    require(mode in ('publish', 'test') and sha(tree) and sha(producer, DIGEST), 'invalid restore request')
    require(not output.exists() and not output.is_symlink(), 'catalog destination already exists')
    validate_run(run, repository, mode)
    validate_artifact(artifact, run, mode, tree)
    if mode == 'publish':
        validate_jobs(jobs, run)
        matching_pulls(pull_requests, run, repository)
    require(archive.is_file() and not archive.is_symlink() and pc.hash_file(archive) == {
        'bytes': artifact['size_in_bytes'], 'sha256': artifact['digest'].removeprefix('sha256:')},
        'GitHub archive SHA-256/size mismatch')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='catalog-reuse-', dir=output.parent) as tmp:
        tmp = Path(tmp)
        names = {transport.BUNDLE, RECORD} if mode == 'publish' else {transport.BUNDLE}
        extract_zip(archive, tmp / 'download', names)
        record = None
        if mode == 'publish':
            require(callable(commit_lookup), 'missing API tested-commit lookup')
            record = read_record(tmp / 'download' / RECORD)
            validate_record(record, run, producer, repository, tree, source_lock, commit_lookup, pull_requests)
            (tmp / 'download' / RECORD).unlink()
        bundle = pc.hash_file(tmp / 'download' / transport.BUNDLE)
        if record is not None:
            require(record['bundle'] == bundle, 'reuse bundle checksum mismatch')
        # No frozen lock and no legacy mode: every file is rehashed and ordinary
        # public freshness applies even to the pinned full-source CI snapshot.
        transport.restore(tmp / 'download', tmp / 'catalog', producer,
                          expected_sha=bundle['sha256'], today=today)
        manifest = pc.manifest(tmp / 'catalog', today)
        complete_layers(manifest)
        no_rollback(manifest, live)
        if record is not None:
            check_source_manifest(record['sourceLock']['value'], manifest)
            require(record['catalog'] == {
                'manifest': pc.hash_file(tmp / 'catalog' / 'manifest.json'),
                'inventory': pc.hash_file(tmp / 'catalog' / pc.INVENTORY),
                'version': manifest['version'], 'snapshot': manifest['snapshot'],
                'created': manifest['created']}, 'complete catalog identity mismatch')
        require(not output.exists() and not output.is_symlink(), 'catalog destination already exists')
        (tmp / 'catalog').rename(output)
    return {'reused': True, 'run_id': run['id'], 'run_attempt': run['run_attempt'],
            'artifact_id': artifact['id'], 'catalog_version': manifest['version'],
            'source_created': manifest['created'], 'source_snapshot': manifest['snapshot']}


class GitHub:
    """Small read-only adapter; gh owns authentication and redirect handling."""
    def __init__(self, repository):
        require(REPOSITORY.fullmatch(repository) is not None, 'invalid repository')
        self.repository = repository

    def get(self, path):
        result = subprocess.run(['gh', 'api', f'/repos/{self.repository}/{path}'],
                                capture_output=True, check=True, timeout=30)
        require(len(result.stdout) <= MAX_JSON_BYTES, 'GitHub metadata exceeds size budget')
        return strict_json(result.stdout)

    def download(self, artifact_id, path):
        with path.open('xb') as stream:
            subprocess.run(['gh', 'api', f'/repos/{self.repository}/actions/artifacts/{artifact_id}/zip'],
                           stdout=stream, stderr=subprocess.PIPE, check=True, timeout=180)
        require(path.stat().st_size <= MAX_ZIP_BYTES, 'GitHub archive exceeds size budget')


def live_manifest(repository):
    require(REPOSITORY.fullmatch(repository) is not None, 'invalid repository')
    owner, name = repository.split('/')
    url = f'https://{owner}.github.io/{name}/data/manifest.json'
    request = urllib.request.Request(url, headers={'User-Agent': 'catalog-reuse/1', 'Cache-Control': 'no-cache'})
    with urllib.request.urlopen(request, timeout=20) as response:
        require(response.status == 200 and response.geturl() == url, 'live manifest response mismatch')
        raw = response.read(MAX_RECORD_BYTES + 1)
    require(len(raw) <= MAX_RECORD_BYTES, 'live manifest exceeds size budget')
    manifest = strict_json(raw)
    source_date(manifest)
    return manifest


FALLBACK_ERRORS = (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError,
                   zipfile.BadZipFile, tarfile.TarError, EOFError)


def restore(output, producer, *, repository, mode, tree, github=None, fetch_live=live_manifest,
            source_lock=SOURCE_LOCK, today=None):
    """Bounded discovery; any unavailable/rejected candidate uses the normal build."""
    output = Path(output)
    require(not output.exists() and not output.is_symlink(), 'catalog destination already exists')
    require(mode in ('publish', 'test') and sha(tree) and sha(producer, DIGEST), 'invalid restore request')
    client = github or GitHub(repository)
    workflow = BUILD_WORKFLOW if mode == 'publish' else PAGES_WORKFLOW
    query = ('&event=pull_request' if mode == 'publish' else '&branch=main')
    reasons = []
    try:
        runs = client.get(f'actions/workflows/{Path(workflow).name}/runs?status=success&per_page=20{query}')
        require(isinstance(runs, dict) and isinstance(runs.get('workflow_runs'), list), 'missing Actions run list')
        live = None
        attempted = 0
        for item in runs['workflow_runs']:
            try:
                validate_run(item, repository, mode)
                run = client.get(f"actions/runs/{item['id']}")
                validate_run(run, repository, mode)
                artifacts = client.get(f"actions/runs/{run['id']}/artifacts?per_page=100")
                expected = (artifact_name(tree, run['id'], run['run_attempt']) if mode == 'publish'
                            else f"public-catalog-{run['id']}-{run['run_attempt']}")
                require(isinstance(artifacts, dict) and isinstance(artifacts.get('artifacts'), list),
                        'missing Actions artifact list')
                candidates = [a for a in artifacts['artifacts'] if mapping(a).get('name') == expected]
                if not candidates:
                    continue
                require(len(candidates) == 1, 'duplicate candidate artifact')
                artifact = candidates[0]
                validate_artifact(artifact, run, mode, tree)
                jobs = (client.get(f"actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs?per_page=100")
                        if mode == 'publish' else None)
                if mode == 'publish':
                    validate_jobs(jobs, run)
                pulls = (client.get(f"commits/{run['head_sha']}/pulls?per_page=100")
                         if mode == 'publish' else None)
                if mode == 'publish':
                    matching_pulls(pulls, run, repository)
                attempted += 1
                if attempted > 3:
                    break
                if live is None:
                    try:
                        live = fetch_live(repository)
                    except FALLBACK_ERRORS as error:
                        return {'reused': False, 'reason': str(error)}
                output.parent.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(prefix='catalog-download-', dir=output.parent) as tmp:
                    archive = Path(tmp) / 'catalog.zip'
                    client.download(artifact['id'], archive)
                    return restore_archive(archive, output, producer, repository=repository, mode=mode,
                                           tree=tree, run=run, artifact=artifact, live=live,
                                           source_lock=source_lock, today=today, jobs=jobs, pull_requests=pulls,
                                           commit_lookup=lambda commit: client.get(f'git/commits/{commit}'))
            except FALLBACK_ERRORS as error:
                reasons.append(str(error))
        return {'reused': False, 'reason': reasons[-1] if reasons else 'no eligible successful catalog artifact'}
    except FALLBACK_ERRORS as error:
        return {'reused': False, 'reason': str(error)}


def emit(result, path):
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    if path:
        with Path(path).open('a', encoding='utf-8') as stream:
            for key, value in result.items():
                value = str(value).lower() if isinstance(value, bool) else str(value)
                stream.write(key + '=' + value.replace('\r', ' ').replace('\n', ' ')[:500] + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    prep = commands.add_parser('prepare')
    prep.add_argument('catalog', type=Path)
    prep.add_argument('output', type=Path)
    prep.add_argument('producer')
    prep.add_argument('--source-lock', type=Path, required=True)
    prep.add_argument('--run-id', type=int, required=True)
    prep.add_argument('--run-attempt', type=int, required=True)
    for key in ('head-sha', 'tested-commit', 'tested-tree'):
        prep.add_argument('--' + key, required=True)
    reuse = commands.add_parser('restore')
    reuse.add_argument('output', type=Path)
    reuse.add_argument('producer')
    reuse.add_argument('--mode', choices=('publish', 'test'), required=True)
    reuse.add_argument('--tree', required=True)
    for command in (prep, reuse):
        command.add_argument('--repository', required=True)
        command.add_argument('--github-output', type=Path)
    args = vars(parser.parse_args())
    command, github_output = args.pop('command'), args.pop('github_output')
    try:
        if command == 'prepare':
            for ref, name in [('HEAD', 'tested_commit'), ('HEAD^{tree}', 'tested_tree')]:
                actual = subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', ref], text=True).strip()
                require(actual == args[name], 'preparation identity differs from checkout')
            require(source_identity(args['source_lock']) == source_identity(SOURCE_LOCK),
                    'preparation source lock differs from checkout')
            result = prepare(**args)
        else:
            result = restore(**args)
        emit(result, github_output)
    except FALLBACK_ERRORS as error:
        parser.exit(1, f'Catalog reuse failed: {error}\n')


if __name__ == '__main__':
    main()
