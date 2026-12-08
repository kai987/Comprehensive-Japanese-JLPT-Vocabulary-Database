"""Acquire content-pinned historical inputs; never substitute today's dictionary.

Release assets are durable copies of already verified public inputs. Actions
artifacts are an exact-SHA bootstrap fallback, not a source of newer fixtures.
This helper is for regression workflows only; Pages uses fresh public sources.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SPEC = json.loads((ROOT / 'ci/frozen-artifacts.json').read_text())
SOURCE_LOCK = ROOT / 'ci/frozen-source-pair.json'
CATALOG_LOCK = ROOT / 'ci/frozen-browser-catalog.json'
SDK_FILES = {'ambiguous-context.json', 'lexical-audit.json', 'lexical-live-smoke.json',
             'live-smoke.json', 'registry.json', 'summary.json'}


def verified(path, expected):
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size != expected['bytes']:
        return False
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest() == expected['sha256']


def run(args, **kwargs):
    return subprocess.run(args, check=True, timeout=180, **kwargs)


def check(kind, directory):
    script, lock = ('public_sources.py', SOURCE_LOCK) if kind == 'sources' else ('public_catalog.py', CATALOG_LOCK)
    command = [sys.executable, str(ROOT / 'scripts' / script), 'check', str(directory)]
    if kind == 'catalog':
        command.append(json.loads(CATALOG_LOCK.read_text())['producer'])
    return subprocess.run(command + ['--frozen-lock', str(lock)], capture_output=True,
                          text=True, timeout=180)


def asset(key, directory, *, local=None):
    expected = SPEC['assets'][key]
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / expected['name']
    if verified(destination, expected):
        return destination
    if destination.is_symlink():
        raise ValueError('refusing symlink asset destination')
    with tempfile.TemporaryDirectory(prefix='frozen-download-', dir=directory) as tmp:
        path = Path(tmp) / expected['name']
        if local is not None and verified(local, expected):
            shutil.copyfile(local, path)
        else:
            result = subprocess.run(['gh', 'release', 'download', SPEC['release'], '--repo',
                                     SPEC['repository'], '--pattern', expected['name'], '--dir', tmp],
                                    capture_output=True, text=True, timeout=180)
            if result.returncode:
                if 'bootstrap_artifact' not in expected:
                    raise ValueError('pinned source unavailable from cache and durable release: ' + key)
                with path.open('wb') as stream:
                    run(['gh', 'api', '/repos/' + SPEC['repository'] + '/actions/artifacts/' +
                         str(expected['bootstrap_artifact']) + '/zip'], stdout=stream)
        if not verified(path, expected):
            raise ValueError('frozen asset SHA-256 or size mismatch: ' + key)
        path.replace(destination)
    return destination


def extract_zip(archive, directory, names, max_bytes):
    """Only the frozen archive's flat, bounded regular-file allowlist is accepted."""
    directory = Path(directory)
    with zipfile.ZipFile(archive) as source:
        members = source.infolist()
        if len(members) != len(names) or {m.filename for m in members} != set(names):
            raise ValueError('unexpected frozen ZIP members')
        if sum(m.file_size for m in members) > max_bytes:
            raise ValueError('frozen ZIP exceeds size budget')
        for member in members:
            mode = member.external_attr >> 16
            path = PurePosixPath(member.filename)
            if (len(path.parts) != 1 or path.is_absolute() or member.is_dir() or
                    '\\' in member.filename or (mode & 0o170000) not in (0, 0o100000)):
                raise ValueError('unsafe frozen ZIP member')
        directory.mkdir(parents=True, exist_ok=True)
        for member in members:
            with source.open(member) as src, (directory / member.filename).open('xb') as dst:
                shutil.copyfileobj(src, dst, 1024 * 1024)


def replace_directory(staged, destination):
    if destination.is_symlink():
        raise ValueError('refusing symlink fixture directory')
    if destination.exists():
        shutil.rmtree(destination)
    staged.rename(destination)


def sources(work):
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    destination = work / 'edrdg-pair'
    cached = check('sources', destination)
    if cached.returncode == 0:
        print(cached.stdout.strip())
        return destination
    with tempfile.TemporaryDirectory(prefix='frozen-sources-', dir=work) as tmp:
        staged = Path(tmp) / 'pair'
        staged.mkdir()
        for key in ('master', 'examples'):
            name = SPEC['assets'][key]['name']
            downloaded = asset(key, Path(tmp) / 'assets', local=destination / name)
            shutil.copyfile(downloaded, staged / name)
        run([sys.executable, str(ROOT / 'scripts/public_sources.py'), 'seal', str(staged),
             '--frozen-lock', str(SOURCE_LOCK)])
        replace_directory(staged, destination)
    return destination


def catalog(destination):
    destination = Path(destination)
    cached = check('catalog', destination)
    if cached.returncode == 0:
        print(cached.stdout.strip())
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='frozen-catalog-', dir=destination.parent) as tmp:
        tmp = Path(tmp)
        downloaded = asset('catalog', tmp / 'assets')
        extract_zip(downloaded, tmp / 'transfer', {'catalog.tar.zst'}, 750 * 1024 * 1024)
        producer = json.loads(CATALOG_LOCK.read_text())['producer']
        run([sys.executable, str(ROOT / 'ci/catalog_transport.py'), 'restore', str(tmp / 'transfer'),
             str(tmp / 'validated'), producer, '--sha256', SPEC['assets']['catalog']['bundle_sha256'],
             '--frozen-lock', str(CATALOG_LOCK)])
        replace_directory(tmp / 'validated', destination)


def sdk(destination):
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='frozen-sdk-', dir=destination.parent) as tmp:
        tmp = Path(tmp)
        downloaded = asset('sdk', tmp / 'assets')
        extract_zip(downloaded, tmp / 'validated', SDK_FILES, 32 * 1024 * 1024)
        replace_directory(tmp / 'validated', destination)


def publish(work):
    """Main-only workflow: create missing assets; never overwrite an existing asset."""
    work = Path(work)
    pair = sources(work)
    files = [asset(key, work / 'release', local=pair / SPEC['assets'][key]['name'])
             for key in ('master', 'examples')]
    files += [asset(key, work / 'release') for key in ('catalog', 'sdk')]
    found = subprocess.run(['gh', 'release', 'view', SPEC['release'], '--repo', SPEC['repository']],
                           capture_output=True, text=True, timeout=60)
    if found.returncode:
        target = os.environ.get('GITHUB_SHA')
        if not target:
            raise ValueError('archive publishing requires an explicit workflow commit')
        run(['gh', 'release', 'create', SPEC['release'], '--repo', SPEC['repository'],
             '--target', target, '--title', 'Verified regression fixtures — 2026-12-07',
             '--notes-file', str(ROOT / 'docs/frozen-regression-data.md'), '--latest=false'])
    for key, path in zip(('master', 'examples', 'catalog', 'sdk'), files):
        with tempfile.TemporaryDirectory(prefix='verify-release-', dir=work) as tmp:
            result = subprocess.run(['gh', 'release', 'download', SPEC['release'], '--repo',
                                     SPEC['repository'], '--pattern', path.name, '--dir', tmp],
                                    capture_output=True, text=True, timeout=180)
            if result.returncode:
                run(['gh', 'release', 'upload', SPEC['release'], str(path), '--repo', SPEC['repository']])
                run(['gh', 'release', 'download', SPEC['release'], '--repo', SPEC['repository'],
                     '--pattern', path.name, '--dir', tmp])
            if not verified(Path(tmp) / path.name, SPEC['assets'][key]):
                raise ValueError('durable release asset differs from frozen lock: ' + key)
    print('All four durable release assets independently downloaded and SHA-256 verified.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('sources', 'catalog', 'sdk', 'publish'))
    parser.add_argument('directory', type=Path)
    args = parser.parse_args()
    try:
        globals()[args.command](args.directory)
    except (OSError, ValueError, subprocess.SubprocessError, zipfile.BadZipFile) as error:
        parser.exit(1, f'Frozen input rejected: {error}\n')


if __name__ == '__main__':
    main()
