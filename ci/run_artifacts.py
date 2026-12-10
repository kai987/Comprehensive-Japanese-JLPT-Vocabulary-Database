"""Download small run-local JSON results with an enforced GitHub ZIP digest.

Only named flat regular JSON files are accepted. This is deliberately separate
from catalog_transport, which handles the much larger sealed catalog bundle.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import quote
import zipfile

MAX_BYTES = 64 * 1024 * 1024


def api_json(path, *, timeout=45):
    result = subprocess.run(['gh', 'api', path], capture_output=True, text=True,
                            check=True, timeout=timeout)
    return json.loads(result.stdout)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def checked_run(run, *, repository, run_id, attempt):
    require(type(run_id) is int and type(attempt) is int and run_id > 0 and attempt > 0,
            'invalid run identity')
    require(isinstance(run, dict) and type(run.get('id')) is int
            and type(run.get('run_attempt')) is int
            and run['id'] == run_id and run['run_attempt'] == attempt,
            'workflow run or attempt changed')
    require(isinstance(run.get('repository'), dict)
            and run['repository'].get('full_name') == repository,
            'unexpected workflow repository')
    require(isinstance(run.get('head_sha'), str)
            and re.fullmatch(r'[0-9a-f]{40}', run['head_sha']), 'invalid workflow head SHA')


def checked_metadata(run, listing, *, repository, run_id, attempt, name):
    checked_run(run, repository=repository, run_id=run_id, attempt=attempt)
    require(isinstance(listing, dict) and type(listing.get('total_count')) is int
            and listing['total_count'] == 1,
            'result artifact must be unique')
    rows = listing.get('artifacts')
    require(isinstance(rows, list) and len(rows) == 1, 'incomplete artifact metadata')
    row = rows[0]
    require(isinstance(row, dict) and row.get('name') == name and row.get('expired') is False,
            'missing or expired result artifact')
    owner = row.get('workflow_run')
    require(isinstance(owner, dict) and type(owner.get('id')) is int and owner['id'] == run_id,
            'artifact belongs to another workflow run')
    require(owner.get('head_sha') == run['head_sha'],
            'artifact belongs to another commit')
    require(type(row.get('id')) is int and row['id'] > 0, 'invalid artifact ID')
    require(type(row.get('size_in_bytes')) is int and 0 < row['size_in_bytes'] <= MAX_BYTES,
            'result artifact exceeds size budget')
    require(isinstance(row.get('digest'), str)
            and re.fullmatch(r'sha256:[0-9a-f]{64}', row['digest']),
            'artifact lacks a complete SHA-256 digest')
    return row


def extract(archive, output, metadata, members):
    archive, output = Path(archive), Path(output)
    require(not output.exists() and not output.is_symlink(), 'result destination already exists')
    require(not archive.is_symlink() and archive.is_file(), 'unsafe result archive')
    require(archive.stat().st_size == metadata['size_in_bytes'], 'artifact ZIP size mismatch')
    with archive.open('rb') as stream:
        actual = hashlib.file_digest(stream, 'sha256').hexdigest() if hasattr(hashlib, 'file_digest') else None
    if actual is None:  # Infrastructure tests also run on Python 3.10.
        digest = hashlib.sha256()
        with archive.open('rb') as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(block)
        actual = digest.hexdigest()
    require('sha256:' + actual == metadata['digest'], 'artifact ZIP SHA-256 mismatch')
    require(bool(members) and len(members) == len(set(members))
            and all(re.fullmatch(r'[A-Za-z0-9_-]+\.json', name) for name in members),
            'invalid result member allowlist')
    with zipfile.ZipFile(archive) as source:
        rows = source.infolist()
        require(len(rows) == len(members) and {row.filename for row in rows} == set(members),
                'unexpected or duplicate result archive member')
        require(sum(row.file_size for row in rows) <= MAX_BYTES, 'expanded results exceed budget')
        for row in rows:
            require(not row.is_dir() and (row.external_attr >> 16 & 0o170000) in (0, 0o100000),
                    'result archive member is not a regular file')
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='run-result-', dir=output.parent) as tmp:
            staged = Path(tmp) / 'checked'
            staged.mkdir()
            for row in rows:
                body = source.read(row)
                require(len(body) == row.file_size, 'truncated result member')
                (staged / row.filename).write_bytes(body)
            staged.rename(output)
    return {'artifact_id': metadata['id'], 'name': metadata['name'],
            'zip_sha256': actual, 'zip_bytes': archive.stat().st_size,
            'members': {name: {'bytes': (output / name).stat().st_size,
                               'sha256': hashlib.sha256((output / name).read_bytes()).hexdigest()}
                        for name in members}}


def download(repository, metadata, output, members, *, timeout=120):
    with tempfile.TemporaryDirectory(prefix='download-result-') as tmp:
        archive = Path(tmp) / 'artifact.zip'
        with archive.open('wb') as stream:
            subprocess.run(['gh', 'api', f'/repos/{repository}/actions/artifacts/{metadata["id"]}/zip'],
                           stdout=stream, check=True, timeout=timeout)
        return extract(archive, output, metadata, members)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repository', required=True)
    parser.add_argument('--run-id', type=int, required=True)
    parser.add_argument('--attempt', type=int, required=True)
    parser.add_argument('--name', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--members', nargs='+', required=True)
    args = parser.parse_args()
    try:
        require(re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', args.repository), 'invalid repository')
        require(re.fullmatch(r'[A-Za-z0-9_.-]+', args.name), 'invalid artifact name')
        require(args.name.endswith(f'-{args.run_id}-{args.attempt}'), 'artifact name lacks run/attempt binding')
        endpoint = f'/repos/{args.repository}/actions/runs/{args.run_id}'
        run = api_json(endpoint)
        listing = api_json(endpoint + '/artifacts?per_page=100&name=' + quote(args.name))
        metadata = checked_metadata(run, listing, repository=args.repository, run_id=args.run_id,
                                    attempt=args.attempt, name=args.name)
        result = download(args.repository, metadata, args.output, args.members)
        print(json.dumps(result))
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile, subprocess.SubprocessError) as error:
        parser.exit(1, f'Run artifact rejected: {error}\n')


if __name__ == '__main__':
    main()
