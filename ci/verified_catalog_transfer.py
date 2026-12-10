"""Run-local handoff of a fully checked catalog, including historical CI data.

This transport never makes a catalog eligible for production publication.
Pages promotion uses catalog_reuse with the normal freshness policy instead.
"""

import argparse
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ci import catalog_transport
from scripts import public_catalog as pc
from scripts.frozen_validation import load_lock, validate_lock


def pack(root, output, producer, *, source_lock=None, today=None):
    root, output = Path(root), Path(output)
    pc.require(not output.exists() and not output.is_symlink(), 'transfer destination already exists')
    frozen = load_lock(source_lock, 'source-pair') if source_lock else None
    summary = pc.check(root, producer, today=today, frozen=frozen)
    lock = validate_lock({'schema': 1, 'kind': 'catalog', 'created': summary['created'],
                          'snapshot': summary['snapshot'], 'version': summary['version'],
                          'producer': producer,
                          'inventory_sha256': pc.hash_file(root / pc.INVENTORY)['sha256']}, 'catalog')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='verified-transfer-', dir=output.parent) as tmp:
        staged = Path(tmp) / 'checked'
        staged.mkdir()
        info = catalog_transport.pack(root, staged / 'bundle' / catalog_transport.BUNDLE,
                                      producer, frozen=lock)
        lock_path = staged / 'catalog-lock.json'
        lock_path.write_text(json.dumps(lock, sort_keys=True, separators=(',', ':')) + '\n', encoding='utf-8')
        lock_info = pc.hash_file(lock_path)
        staged.rename(output)
    return {'bundle_sha256': info['sha256'], 'lock_sha256': lock_info['sha256'],
            'catalog_version': summary['version'], 'catalog_files': summary['files']}


def restore(download, output, producer, *, bundle_sha256, lock_sha256):
    download = Path(download)
    pc.require(download.is_dir() and not download.is_symlink(), 'missing verified transfer')
    pc.require({p.name for p in download.iterdir()} == {'bundle', 'catalog-lock.json'},
               'unexpected verified transfer files')
    lock_path = download / 'catalog-lock.json'
    pc.require(lock_path.is_file() and not lock_path.is_symlink()
               and lock_path.stat().st_size <= 65536, 'unsafe transfer lock')
    pc.require(pc.hash_file(lock_path)['sha256'] == lock_sha256, 'transfer lock SHA-256 mismatch')
    lock = load_lock(lock_path, 'catalog')
    pc.require(lock['producer'] == producer, 'transfer producer mismatch')
    return catalog_transport.restore(download / 'bundle', output, producer,
                                     expected_sha=bundle_sha256, frozen=lock)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for command in ('pack', 'restore'):
        child = sub.add_parser(command)
        child.add_argument('input', type=Path)
        child.add_argument('output', type=Path)
        child.add_argument('producer')
        if command == 'pack':
            child.add_argument('--source-lock', type=Path)
            child.add_argument('--github-output', type=Path)
        else:
            child.add_argument('--bundle-sha256', required=True)
            child.add_argument('--lock-sha256', required=True)
    args = parser.parse_args()
    if args.command == 'pack':
        result = pack(args.input, args.output, args.producer, source_lock=args.source_lock)
        if args.github_output:
            with args.github_output.open('a', encoding='utf-8') as stream:
                for key, value in result.items():
                    stream.write(f'{key}={value}\n')
    else:
        result = restore(args.input, args.output, args.producer,
                         bundle_sha256=args.bundle_sha256, lock_sha256=args.lock_sha256)
    print(json.dumps(result))


if __name__ == '__main__':
    main()
