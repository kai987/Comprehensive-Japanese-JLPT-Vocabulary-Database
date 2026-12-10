"""Wait for an authenticated result from a concurrent job in this run attempt.

Only an empty, successful artifact listing is retryable. GitHub errors, stale
identities, invalid archives and a failed producer are never cache fallbacks.
The strict benchmark join remains responsible for validating the result body.
"""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ci.run_artifacts import api_json, checked_metadata, checked_run, download, require

MAX_TIMEOUT_SECONDS = 600
POLL_SECONDS = 5
ACTIVE_STATUSES = frozenset(('queued', 'in_progress', 'waiting', 'requested', 'pending'))


def checked_producer(jobs, run, name, *, required):
    require(isinstance(jobs, dict) and isinstance(jobs.get('jobs'), list)
            and type(jobs.get('total_count')) is int
            and jobs['total_count'] == len(jobs['jobs']) <= 100,
            'incomplete run-attempt jobs metadata')
    require(all(isinstance(job, dict) for job in jobs['jobs']), 'invalid job metadata')
    matches = [job for job in jobs['jobs'] if job.get('name') == name]
    require(len(matches) <= 1, 'duplicate producer job: ' + name)
    if not matches:
        require(not required, 'result artifact has no producer job: ' + name)
        return
    job = matches[0]
    require(type(job.get('run_id')) is int and job['run_id'] == run['id']
            and type(job.get('run_attempt')) is int and job['run_attempt'] == run['run_attempt']
            and job.get('head_sha') == run['head_sha'], 'producer job identity mismatch')
    if job.get('status') == 'completed':
        require(job.get('conclusion') == 'success',
                'producer job did not succeed: ' + name + ' (' + str(job.get('conclusion')) + ')')
    else:
        require(job.get('status') in ACTIVE_STATUSES and job.get('conclusion') is None,
                'invalid producer job state: ' + name)


def wait_for_artifact(*, repository, run_id, attempt, name, output, members,
                      producer_job, timeout_seconds=MAX_TIMEOUT_SECONDS):
    require(isinstance(repository, str)
            and re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repository), 'invalid repository')
    require(type(run_id) is int and type(attempt) is int and run_id > 0 and attempt > 0,
            'invalid run identity')
    require(isinstance(name, str) and re.fullmatch(r'[A-Za-z0-9_.-]+', name)
            and name.endswith(f'-{run_id}-{attempt}'), 'artifact name lacks run/attempt binding')
    require(isinstance(producer_job, str) and re.fullmatch(r'[A-Za-z0-9_-]+', producer_job),
            'invalid producer job name')
    require(type(timeout_seconds) is int and 0 < timeout_seconds <= MAX_TIMEOUT_SECONDS,
            'timeout must be between 1 and 600 seconds')
    require(bool(members) and len(members) == len(set(members))
            and all(isinstance(member, str) and re.fullmatch(r'[A-Za-z0-9_-]+\.json', member)
                    for member in members), 'invalid result member allowlist')
    output = Path(output)
    require(not output.exists() and not output.is_symlink(), 'result destination already exists')
    endpoint = f'/repos/{repository}/actions/runs/{run_id}'
    jobs_endpoint = endpoint + f'/attempts/{attempt}/jobs?per_page=100'
    listing_endpoint = endpoint + '/artifacts?per_page=100&name=' + quote(name)
    deadline = time.monotonic() + timeout_seconds
    head_sha = None

    def remaining(limit):
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError('timed out waiting for result artifact: ' + name)
        return min(limit, left)

    def current_run():
        nonlocal head_sha
        run = api_json(endpoint, timeout=remaining(45))
        checked_run(run, repository=repository, run_id=run_id, attempt=attempt)
        require(head_sha is None or run['head_sha'] == head_sha, 'workflow head changed while waiting')
        head_sha = run['head_sha']
        require(run.get('status') in ACTIVE_STATUSES | {'completed'}, 'invalid workflow run state')
        if run['status'] == 'completed':
            require(run.get('conclusion') == 'success', 'workflow run did not succeed')
        else:
            require(run.get('conclusion') is None, 'invalid workflow run conclusion')
        return run

    while True:
        run = current_run()
        listing = api_json(listing_endpoint, timeout=remaining(45))
        absent = (isinstance(listing, dict) and type(listing.get('total_count')) is int
                  and listing['total_count'] == 0 and listing.get('artifacts') == [])
        metadata = None if absent else checked_metadata(
            run, listing, repository=repository, run_id=run_id, attempt=attempt, name=name)
        jobs = api_json(jobs_endpoint, timeout=remaining(45))
        checked_producer(jobs, run, producer_job, required=not absent)
        if absent:
            require(run['status'] != 'completed', 'completed workflow is missing its result artifact')
            time.sleep(remaining(POLL_SECONDS))
            continue
        # Keep the verified files private until the deadline and current attempt
        # have also been checked after the potentially slow archive download.
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='waiting-result-', dir=output.parent) as tmp:
            staged = Path(tmp) / 'checked'
            receipt = download(repository, metadata, staged, members, timeout=remaining(120))
            run = current_run()
            jobs = api_json(jobs_endpoint, timeout=remaining(45))
            checked_producer(jobs, run, producer_job, required=True)
            remaining(1)
            require(not output.exists() and not output.is_symlink(), 'result destination already exists')
            staged.rename(output)
        return {**receipt, 'repository': repository, 'run_id': run_id, 'run_attempt': attempt,
                'head_sha': head_sha, 'producer_job': producer_job}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repository', required=True)
    parser.add_argument('--run-id', type=int, required=True)
    parser.add_argument('--attempt', type=int, required=True)
    parser.add_argument('--name', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--members', nargs='+', required=True)
    parser.add_argument('--producer-job', required=True)
    parser.add_argument('--timeout-seconds', type=int, default=MAX_TIMEOUT_SECONDS)
    parser.add_argument('--github-output', type=Path)
    args = parser.parse_args()
    try:
        result = wait_for_artifact(repository=args.repository, run_id=args.run_id, attempt=args.attempt,
                                   name=args.name, output=args.output, members=args.members,
                                   producer_job=args.producer_job, timeout_seconds=args.timeout_seconds)
        encoded = json.dumps(result, sort_keys=True)
        if args.github_output:
            with args.github_output.open('a', encoding='utf-8') as stream:
                stream.write('artifact_id=' + str(result['artifact_id']) + '\n')
                stream.write('zip_sha256=' + result['zip_sha256'] + '\n')
                stream.write('receipt=' + encoded + '\n')
                if 'cold.json' in result['members']:
                    stream.write('cold_sha256=' + result['members']['cold.json']['sha256'] + '\n')
        print(encoded)
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile, subprocess.SubprocessError) as error:
        parser.exit(1, f'Run artifact rejected: {error}\n')


if __name__ == '__main__':
    main()
