#!/usr/bin/env python3
"""Bind live HTTP content to an already accepted full-build report.

Optional saved GitHub Pages metadata verifies the exact merge/run separately.
An unchanged manifest alone is never treated as proof of a new deployment.
This script does not query the GitHub API and never rebuilds or publishes data.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
import urllib.error
import urllib.request


REPOSITORY = 'kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database'
BASE = 'https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/'
PAGES_WORKFLOW = '.github/workflows/pages.yml'
MAX_HTTP_BYTES = 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def now():
    return datetime.now(timezone.utc).isoformat()


def proof(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def parse(raw):
    def unique(pairs):
        value = {}
        for key, child in pairs:
            require(key not in value, 'duplicate JSON key: ' + key)
            value[key] = child
        return value

    def invalid(value):
        raise ValueError('non-finite JSON constant: ' + value)

    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def read(path):
    require(path.is_file() and not path.is_symlink(), 'not a regular evidence file: ' + str(path))
    raw = path.read_bytes()
    return parse(raw), proof(raw)


def accepted_manifest(directory):
    report, report_proof = read(directory / 'full-build.json')
    require(report.get('equivalent') is True, 'full-build report did not pass equivalence')
    binding = report['scenario_evidence']
    require(binding['file'] == 'full-build-scenarios.json', 'unexpected scenario evidence filename')
    scenarios, scenarios_proof = read(directory / binding['file'])
    require(scenarios_proof['sha256'] == binding['sha256'], 'scenario file SHA-256 differs from accepted report')
    candidate = scenarios['candidate']
    candidate_sha = hashlib.sha256(canonical(candidate)).hexdigest()
    require(candidate_sha == binding['digests']['candidate'], 'candidate proof differs from accepted report')
    manifest, files = candidate['public_manifest'], candidate['public_files']
    require(isinstance(manifest, dict) and isinstance(files, dict) and files, 'missing public evidence')
    require(type(manifest.get('bytes')) is int and manifest['bytes'] > 0, 'missing report-only byte aggregate')
    for name, item in files.items():
        require(isinstance(item, dict) and set(item) == {'bytes', 'sha256'}
                and type(item['bytes']) is int and item['bytes'] >= 0
                and isinstance(item['sha256'], str) and re.fullmatch(r'[0-9a-f]{64}', item['sha256']),
                'invalid accepted file proof: ' + name)
    aggregate = sum(item['bytes'] for item in files.values())
    require(manifest['bytes'] == aggregate, 'report-only bytes is not the complete public file total')
    served = {key: value for key, value in manifest.items() if key != 'bytes'}
    expected = files['manifest.json']
    require(0 < expected['bytes'] <= MAX_HTTP_BYTES, 'accepted manifest exceeds HTTP byte budget')
    return served, expected, {
        'directory': str(directory.resolve()), 'report': report_proof,
        'scenario_file': scenarios_proof, 'candidate_evidence_sha256': candidate_sha,
        'execution': report.get('execution'), 'public_file_count': len(files),
        'public_file_bytes': aggregate, 'report_only_aggregate_fields': ['bytes'],
        'report_only_aggregate_verified': True,
    }


def pages_metadata(path, merge_sha, run_id):
    saved, metadata_proof = read(path)
    run = saved['run'] if 'run' in saved else saved
    require(isinstance(run, dict) and type(run.get('id')) is int and run['id'] == run_id,
            'Pages metadata run ID mismatch')
    require(run.get('head_sha') == merge_sha, 'Pages metadata is for another commit')
    require(run.get('status') == 'completed' and run.get('conclusion') == 'success',
            'exact merge Pages run has not completed successfully')
    require(run.get('repository', {}).get('full_name') == REPOSITORY
            and run.get('path') == PAGES_WORKFLOW and run.get('head_branch') == 'main'
            and run.get('event') in ('push', 'workflow_dispatch'),
            'metadata is not a main Pages publication run')
    expected_url = f'https://github.com/{REPOSITORY}/actions/runs/{run_id}'
    require(run.get('html_url') == expected_url, 'Pages run URL mismatch')
    result = {'file': str(path.resolve()), 'file_proof': metadata_proof,
              'run_id': run_id, 'head_sha': merge_sha, 'url': expected_url,
              'status': run['status'], 'conclusion': run['conclusion'],
              'run_attempt': run.get('run_attempt'), 'updated_at': run.get('updated_at'),
              'scope': 'Saved GitHub metadata validated locally; no Actions API request by this script.'}
    if 'run' in saved and 'jobs' in saved:
        jobs = saved['jobs']
        require(isinstance(jobs, dict) and isinstance(jobs.get('jobs'), list)
                and type(jobs.get('total_count')) is int
                and jobs['total_count'] == len(jobs['jobs']), 'incomplete Pages jobs metadata')
        verified = []
        for name in ('catalog', 'frontend', 'deploy'):
            selected = [job for job in jobs['jobs'] if job.get('name') == name]
            require(len(selected) == 1, 'missing or duplicate Pages job: ' + name)
            job = selected[0]
            require(job.get('run_id') == run_id and job.get('run_attempt') == run.get('run_attempt')
                    and job.get('head_sha') == merge_sha
                    and job.get('status') == 'completed' and job.get('conclusion') == 'success',
                    'exact merge Pages job did not succeed: ' + name)
            verified.append({'name': name, 'id': job['id'], 'completed_at': job.get('completed_at')})
        result['successful_publication_jobs'] = verified
    return result


def get(url):
    started = now()
    request = urllib.request.Request(url, headers={'User-Agent': 'Vocabulary-CI-live-acceptance/2',
                                                  'Cache-Control': 'no-cache'})
    try:
        response = urllib.request.urlopen(request, timeout=30)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        require(response.url.startswith(BASE), 'HTTP response redirected away from the expected HTTPS site')
        raw = response.read(MAX_HTTP_BYTES + 1)
        require(len(raw) <= MAX_HTTP_BYTES, 'HTTP response exceeds byte budget')
        return {'requested_url': url, 'url': response.url, 'status': response.status,
                **proof(raw), 'raw': raw, 'content_type': response.headers.get('Content-Type'),
                'response_date': response.headers.get('Date'),
                'request_started_at_utc': started, 'checked_at_utc': now()}


def verify(args, *, fetch=get):
    receipt = {'schema': 1, 'status': 'FAIL', 'started_at_utc': now(),
               'merge_sha': args.merge_sha, 'pages_run_id': args.pages_run_id,
               'exact_merge_pages_run_success_verified': False,
               'accepted_report_manifest_bytes_exact_match': False,
               'accepted_report_served_manifest_fields_exact_match': False,
               'deployment_evidence_scope': 'HTTP content equality alone does not prove a new deployment; '
                                            'merge/run IDs without verified metadata are supplied labels.'}
    try:
        expected, expected_proof, report_binding = accepted_manifest(args.accepted_report_dir)
        receipt['accepted_report'] = report_binding
        receipt['expected_manifest_proof'] = expected_proof
        receipt['expected_version'] = expected['version']
        # Do this before opening either URL. A stale successful manifest cannot
        # compensate for a failed, PR-only, or different-commit Pages run.
        if args.pages_run_metadata is not None:
            receipt['pages_run_metadata'] = pages_metadata(args.pages_run_metadata, args.merge_sha, args.pages_run_id)
            receipt['exact_merge_pages_run_success_verified'] = True
            receipt['deployment_evidence_scope'] = (
                'Exact merge Pages success is supported by saved run metadata; HTTP independently '
                'confirms accepted content. Manifest equality itself does not establish deployment recency.')
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(fetch, url) for url in (BASE, BASE + 'data/manifest.json')]
            page, manifest = [future.result() for future in futures]
        for name, response in (('homepage', page), ('manifest', manifest)):
            receipt[name] = {key: value for key, value in response.items() if key != 'raw'}
        require(page['status'] == manifest['status'] == 200, 'homepage or manifest did not return HTTP 200')
        observed = parse(manifest['raw'])
        require(isinstance(observed, dict), 'live manifest is not a JSON object')
        receipt['public_manifest'] = observed
        require(canonical(observed) == canonical(expected), 'live manifest JSON differs from accepted served fields')
        receipt['accepted_report_served_manifest_fields_exact_match'] = True
        require(proof(manifest['raw']) == expected_proof, 'live manifest raw bytes/SHA-256 differ from accepted proof')
        receipt['accepted_report_manifest_bytes_exact_match'] = True
        receipt['report_only_aggregate_fields'] = ['bytes']
        receipt['status'] = 'PASS'
    except (OSError, ValueError, KeyError, TypeError) as error:
        receipt['error'] = str(error)
    receipt['checked_at_utc'] = now()
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--accepted-report-dir', required=True, type=Path)
    parser.add_argument('--merge-sha', required=True)
    parser.add_argument('--pages-run-id', required=True, type=int)
    parser.add_argument('--receipt', required=True, type=Path)
    parser.add_argument('--pages-run-metadata', type=Path,
                        help='Saved raw GitHub run JSON, or a {run, jobs} envelope, checked before HTTP')
    args = parser.parse_args()
    if not re.fullmatch(r'[0-9a-f]{40}', args.merge_sha) or args.pages_run_id <= 0:
        parser.error('a full lowercase 40-character merge SHA and positive Pages run ID are required')
    if args.receipt.exists() or args.receipt.is_symlink():
        parser.error('receipt already exists; choose a new path to preserve the prior observation')
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    receipt = verify(args)
    with args.receipt.open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n')
    print(json.dumps({'status': receipt['status'], 'receipt': str(args.receipt.resolve()),
                      'merge_sha': args.merge_sha, 'pages_run_id': args.pages_run_id,
                      'exact_merge_pages_run_success_verified': receipt['exact_merge_pages_run_success_verified'],
                      'error': receipt.get('error'), 'version': receipt.get('public_manifest', {}).get('version')},
                     ensure_ascii=False))
    return 0 if receipt['status'] == 'PASS' else 1


if __name__ == '__main__':
    sys.exit(main())
