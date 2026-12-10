"""Scratch-only paired producer measurement on one read-only master/source set."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import resource
import shutil
import sqlite3
import statistics
import subprocess
import sys
import time


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def save(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def implementation(repo):
    return {str(p.relative_to(repo)): digest(p) for p in sorted((repo / 'scripts').rglob('*'))
            if p.is_file() and '__pycache__' not in p.parts and p.suffix not in ('.pyc', '.pyo')}


def source_identity(master, sources):
    return {'master': {'bytes': master.stat().st_size, 'sha256': digest(master)},
            'sources': {p.name: {'bytes': p.stat().st_size, 'sha256': digest(p)}
                        for p in sorted(sources.iterdir()) if p.is_file()}}


def worker(args):
    repo = args.worker.resolve()
    sys.path.insert(0, str(repo))
    from scripts import japanese_layer
    args.output.mkdir(parents=True, exist_ok=False)
    start_cpu = time.process_time()
    started = time.perf_counter()
    manifest = japanese_layer.write_layer(args.master, args.output / 'layer', args.sources)
    wall = time.perf_counter() - started
    cpu = time.process_time() - start_cpu
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    files = {p.relative_to(args.output / 'layer').as_posix():
             {'bytes': p.stat().st_size, 'sha256': digest(p)}
             for p in sorted((args.output / 'layer').rglob('*')) if p.is_file()}
    require(len(files) == 258 and set(files) == set(japanese_layer.FILES),
            'Japanese layer file set differs')
    result = {'wall_seconds': wall, 'cpu_seconds': cpu, 'peak_rss_bytes': peak,
              'manifest': manifest, 'files': files, 'repo': str(repo),
              'implementation': implementation(repo)}
    save(args.output / 'result.json', result)


def main(args):
    require(args.pairs >= 1, 'at least one pair is required')
    args.output.mkdir(parents=True, exist_ok=False)
    repos = {'baseline': args.baseline.resolve(), 'candidate': args.candidate.resolve()}
    before = source_identity(args.master, args.sources)
    code = {name: implementation(repo) for name, repo in repos.items()}
    with sqlite3.connect(args.master.resolve().as_uri() + '?mode=ro', uri=True) as db:
        require(db.execute('PRAGMA integrity_check').fetchone() == ('ok',), 'master integrity failed')
        require(db.execute('SELECT COUNT(*) FROM entries').fetchone() == (219427,), 'master count differs')
    samples = []
    reference = None
    for pair in range(1, args.pairs + 1):
        order = ('baseline', 'candidate') if pair % 2 else ('candidate', 'baseline')
        for name in order:
            destination = args.output / f'{len(samples)+1:02d}-{name}'
            started = time.perf_counter()
            subprocess.run([sys.executable, __file__, '--worker', str(repos[name]),
                            '--master', str(args.master), '--sources', str(args.sources),
                            '--output', str(destination)], check=True,
                           env={**os.environ, 'PYTHONHASHSEED': '0', 'PYTHONDONTWRITEBYTECODE': '1'})
            elapsed = time.perf_counter() - started
            result = json.loads((destination / 'result.json').read_text())
            require(result['implementation'] == code[name], 'implementation changed during experiment')
            proof = {'manifest': result['manifest'], 'files': result['files']}
            if reference is None:
                reference = proof
            require(proof == reference, 'producer output changed')
            sample = {'variant': name, 'pair': pair, 'subprocess_wall_seconds': elapsed,
                      **{key: result[key] for key in ('wall_seconds', 'cpu_seconds', 'peak_rss_bytes')}}
            samples.append(sample)
            print(json.dumps(sample), flush=True)
            save(args.output / 'progress.json', samples)
            # Retain the first pair's full files; later outputs are temporary.
            if pair > 1:
                shutil.rmtree(destination / 'layer')
    after = source_identity(args.master, args.sources)
    require(before == after, 'read-only master or archives changed')
    require(code == {name: implementation(repo) for name, repo in repos.items()}, 'code changed')
    metrics = {}
    for key in ('wall_seconds', 'cpu_seconds', 'peak_rss_bytes'):
        metrics[key] = {name: statistics.median(s[key] for s in samples if s['variant'] == name)
                        for name in repos}
        b, c = metrics[key]['baseline'], metrics[key]['candidate']
        metrics[key].update(difference=c-b, reduction_percent=(b-c)/b*100)
    report = {'status': 'PASS', 'scope': 'Fresh-process complete Japanese producer, alternating same-host pairs; import/preflight excluded from call wall; no profiler; filesystem page cache warmed by input verification.',
              'pairs': args.pairs, 'samples': samples, 'medians': metrics,
              'output': reference, 'inputs': before, 'implementations': code,
              'environment': {'python': sys.version, 'platform': platform.platform(),
                              'affinity': sorted(os.sched_getaffinity(0))},
              'read_only_inputs_unchanged': True, 'all_258_files_equal': True}
    save(args.output / 'comparison.json', report)
    print(json.dumps({'status': 'PASS', 'medians': metrics}), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path)
    parser.add_argument('--candidate', type=Path)
    parser.add_argument('--worker', type=Path)
    parser.add_argument('--master', type=Path, required=True)
    parser.add_argument('--sources', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--pairs', type=int, default=3)
    options = parser.parse_args()
    if options.worker:
        worker(options)
    else:
        main(options)
