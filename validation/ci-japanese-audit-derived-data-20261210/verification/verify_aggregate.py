"""Check the final diagnostics ZIP against the exact workflow copy order."""
import argparse
import hashlib
import json
from pathlib import Path

from verify_quality_browser import artifact, canonical, proof, read, require


def files(root):
    result = {}
    for path in sorted(root.rglob('*')):
        require(not path.is_symlink(), 'symlink in diagnostic tree')
        if path.is_file():
            data = path.read_bytes()
            result[path.relative_to(root).as_posix()] = {
                'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
        else:
            require(path.is_dir(), 'nonregular diagnostic entry')
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('artifacts', 'run', 'output'):
        p.add_argument('--' + name, type=Path, required=True)
    p.add_argument('--run-id', required=True, type=int)
    p.add_argument('--head', required=True)
    p.add_argument('--attempt', required=True, type=int)
    args = p.parse_args()
    run = read(args.run)
    require(run['id'] == args.run_id and run['run_attempt'] == args.attempt
            and run['head_sha'] == args.head
            and run['status'] == 'completed' and run['conclusion'] == 'success',
            'unexpected or unsuccessful run')
    suffix = '-' + str(args.run_id) + '-' + str(args.attempt)
    expected, sources, collisions = {}, [], []
    for prefix, subdir in [('ci-cold-diagnostics', ''), ('ci-quality-diagnostics', ''),
                           ('ci-seed-diagnostics', 'seed-join/'),
                           ('ci-assembled-diagnostics', ''), ('ci-browser-diagnostics', '')]:
        name = prefix + suffix
        source_folder, source_transport = artifact(args.artifacts, run, name)
        inventory = files(source_folder)
        require(inventory, 'missing source diagnostics: ' + name)
        sources.append({'artifact': name, 'destination_prefix': subdir, 'files': len(inventory),
                        'transport': source_transport})
        for relative, item in inventory.items():
            target = subdir + relative
            if target in expected:
                collisions.append({'path': target, 'last_source': name})
            expected[target] = item
    folder, transport = artifact(args.artifacts, run, 'production-build-comparison')
    actual = files(folder)
    require(canonical(actual) == canonical(expected), 'final diagnostics do not preserve the exact source files/copy order')
    receipt = {'schema': 1, 'status': 'PASS', 'run_id': run['id'], 'run_attempt': run['run_attempt'],
               'head_sha': run['head_sha'], 'run_metadata': proof(args.run),
               'artifact': transport, 'files': len(actual),
               'source_artifacts': sources, 'copy_order_collisions': collisions,
               'all_files_equal_workflow_sources': True,
               'total_uncompressed_bytes': sum(value['bytes'] for value in actual.values()),
               'inventory_sha256': hashlib.sha256(canonical(actual)).hexdigest(),
               'scope': 'Every final aggregate ZIP member, raw GitHub digest, and exact source diagnostic file checked.',
               'verifier': proof(Path(__file__))}
    args.output.write_text(json.dumps(receipt, indent=2, sort_keys=True) + '\n')
    print(json.dumps(receipt, sort_keys=True))


if __name__ == '__main__':
    main()
