#!/usr/bin/env python3
"""Fresh-process paired source parsing; timings exclude output serialization."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import resource
import statistics
import subprocess
import sys
import time


def file_proof(path):
    path = Path(path)
    digest = hashlib.sha256()
    size = 0
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            size += len(block)
            digest.update(block)
    return {'bytes': size, 'sha256': digest.hexdigest()}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def write(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2,
                                   allow_nan=False) + '\n', encoding='utf-8')


def snapshot(baseline, candidate, sources):
    before = {}
    for label, repo in [('baseline', baseline), ('candidate', candidate)]:
        before[label] = {name: file_proof(repo / 'scripts' / name)
                         for name in ('japanese_sources.py', 'japanese-source-lock.json')}
    if before['baseline']['japanese-source-lock.json'] != before['candidate']['japanese-source-lock.json']:
        raise ValueError('source locks differ')
    lock = json.loads((baseline / 'scripts/japanese-source-lock.json').read_text())
    before['archives'] = {}
    for item in lock['files']:
        proof = file_proof(sources / item['filename'])
        if proof != {key: item[key] for key in ('bytes', 'sha256')}:
            raise ValueError('source archive differs from lock')
        before['archives'][item['filename']] = proof
    return before


def child(repo, sources):
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(repo))
    from scripts import japanese_sources
    from lxml import etree
    before = resource.getrusage(resource.RUSAGE_SELF)
    started = time.perf_counter()
    records, credits, stats = japanese_sources._load(sources)
    elapsed = time.perf_counter() - started
    after = resource.getrusage(resource.RUSAGE_SELF)
    # The canonical output includes every source field, complete credits and
    # complete statistics. Serialization is excluded from the timed interval.
    raw = canonical([records, credits, stats])
    result = {
        'elapsed_seconds': elapsed,
        'cpu_seconds': after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime,
        'load_peak_rss_kib': after.ru_maxrss,
        'output_bytes': len(raw), 'output_sha256': hashlib.sha256(raw).hexdigest(),
        'records': len(records), 'credits': len(credits), 'stats': stats,
        'implementation': file_proof(repo / 'scripts/japanese_sources.py'),
        'python': sys.version, 'lxml': etree.LXML_VERSION, 'libxml': etree.LIBXML_VERSION,
    }
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))


def main(args):
    if args.child:
        child(args.repo.resolve(), args.sources.resolve())
        return
    baseline, candidate, sources, output = (
        args.baseline.resolve(), args.candidate.resolve(), args.sources.resolve(), args.output.resolve())
    output.mkdir(parents=True, exist_ok=True)
    before = snapshot(baseline, candidate, sources)
    result = {
        'schema': 1, 'status': 'running',
        'scope': 'Full pinned source load only; fresh subprocess, default GC, warm filesystem cache. Not full CI.',
        'timing_scope': '_load call only; excludes imports, source snapshot checks and output serialization',
        'memory_scope': 'Per-process ru_maxrss sampled immediately after _load, before output serialization, KiB on Linux',
        'baseline_repo': str(baseline), 'candidate_repo': str(candidate), 'source_dir': str(sources),
        'snapshot_before': before, 'driver': file_proof(__file__),
        'environment': {'platform': platform.platform(), 'machine': platform.machine(),
                        'affinity': sorted(os.sched_getaffinity(0)), 'python_executable': sys.executable,
                        'cpu_models': sorted({line.split(':', 1)[1].strip() for line in Path('/proc/cpuinfo').read_text().splitlines()
                                              if line.startswith('model name')}),
                        'python_hash_seed': '0', 'load_average_before': list(os.getloadavg())},
        'samples': [],
    }
    write(output / 'comparison.json', result)
    order = [(1, 'baseline'), (1, 'candidate'), (2, 'candidate'),
             (2, 'baseline'), (3, 'baseline'), (3, 'candidate')]
    for index, (pair, variant) in enumerate(order, 1):
        repo = baseline if variant == 'baseline' else candidate
        command = [sys.executable, '-B', str(Path(__file__).resolve()), '--child', '--repo', str(repo), '--sources', str(sources)]
        env = dict(os.environ, PYTHONHASHSEED='0', PYTHONDONTWRITEBYTECODE='1')
        completed = subprocess.run(command, capture_output=True, text=True, check=True, env=env)
        sample = {'index': index, 'pair': pair, 'variant': variant, **json.loads(completed.stdout)}
        if completed.stderr:
            sample['stderr'] = completed.stderr
        result['samples'].append(sample)
        write(output / f'{index:02d}-{variant}.json', sample)
        write(output / 'comparison.json', result)
        print(json.dumps({key: sample[key] for key in ('index', 'pair', 'variant', 'elapsed_seconds', 'cpu_seconds', 'load_peak_rss_kib', 'output_sha256')}), flush=True)
    after = snapshot(baseline, candidate, sources)
    if before != after:
        raise ValueError('measured inputs or implementation changed')
    if len({(s['output_bytes'], s['output_sha256']) for s in result['samples']}) != 1:
        raise ValueError('complete source output differs')
    groups = {name: [s for s in result['samples'] if s['variant'] == name]
              for name in ('baseline', 'candidate')}
    summary = {name: {key + '_median': statistics.median(s[key] for s in values)
                      for key in ('elapsed_seconds', 'cpu_seconds', 'load_peak_rss_kib')}
               for name, values in groups.items()}
    b = summary['baseline']['elapsed_seconds_median']
    c = summary['candidate']['elapsed_seconds_median']
    summary['median_wall_reduction_percent'] = (b - c) / b * 100
    summary['paired_wall_savings_seconds'] = [next(s['elapsed_seconds'] for s in groups['baseline'] if s['pair'] == pair)
                                            - next(s['elapsed_seconds'] for s in groups['candidate'] if s['pair'] == pair)
                                            for pair in range(1, 4)]
    result.update(status='passed', snapshot_after=after, full_output_equal=True, summary=summary)
    result['environment']['load_average_after'] = list(os.getloadavg())
    write(output / 'comparison.json', result)
    print(json.dumps({'status': 'passed', 'summary': summary}), flush=True)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--child', action='store_true')
    for name in ('repo', 'baseline', 'candidate', 'sources', 'output'):
        p.add_argument('--' + name, type=Path)
    main(p.parse_args())
