#!/usr/bin/env python3
"""One normal source load with observational GC timing and an early durable receipt."""
from collections import Counter
import gc
import hashlib
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import time

ROOT = Path('/workspace/scratch/d0bca42b954a/ci-round3')
REPO = Path('/workspace/scratch/d0bca42b954a/vocab-ci-round3-baseline')
SOURCES = Path('/workspace/scratch/83b9237bce6f/ci-opt-work/sources/japanese')
COMMIT = '943b16d5baf342704b1cd9aa3627f82f2d770bde'
CPUS = {0, 1, 2, 3}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def file_info(path):
    require(path.is_file() and not path.is_symlink(), 'not a regular input: ' + str(path))
    with path.open('rb') as stream:
        return {'bytes': path.stat().st_size, 'sha256': hashlib.file_digest(stream, 'sha256').hexdigest()}


def durable_new(path, data):
    with path.open('x') as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())


def main():
    receipt = ROOT / 'source-loader-gc-diagnostic.json'
    require(not receipt.exists(), 'GC diagnostic receipt exists; do not repeat this run')
    require(subprocess.check_output(['git', '-C', str(REPO), 'rev-parse', 'HEAD'], text=True).strip() == COMMIT
            and not subprocess.check_output(['git', '-C', str(REPO), 'status', '--porcelain'], text=True).strip(),
            'frozen baseline changed')
    require(CPUS <= os.sched_getaffinity(0), 'four-CPU affinity unavailable')
    os.sched_setaffinity(0, CPUS)
    require(set(os.sched_getaffinity(0)) == CPUS, 'four-CPU affinity did not take effect')
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(REPO))
    from scripts import japanese_sources
    lock = japanese_sources.load_lock()
    source_files = {row['filename']: file_info(SOURCES / row['filename']) for row in lock['files']}
    require(all(source_files[row['filename']] == {key: row[key] for key in ('bytes', 'sha256')}
                for row in lock['files']), 'pinned source identity mismatch')
    provenance = {'repo': str(REPO), 'commit': COMMIT, 'python': sys.version,
                  'source_directory': str(SOURCES), 'affinity': sorted(os.sched_getaffinity(0)),
                  'source_files': source_files, 'source_code': file_info(REPO / 'scripts/japanese_sources.py'),
                  'source_lock': file_info(REPO / 'scripts/japanese-source-lock.json'),
                  'driver': file_info(Path(__file__))}
    rows = {generation: {'collections': 0, 'wall_seconds': 0.0, 'max_wall_seconds': 0.0,
                          'collected': 0, 'uncollectable': 0} for generation in range(3)}
    starts, callback_errors = {}, []
    active = False

    def observe(phase, info):
        now = time.perf_counter()
        if not active:
            return
        generation = info['generation']
        if phase == 'start':
            if generation in starts:
                callback_errors.append('nested generation ' + str(generation))
            starts[generation] = now
        elif phase == 'stop':
            began = starts.pop(generation, None)
            if began is None:
                callback_errors.append('missing start for generation ' + str(generation))
                return
            seconds = now - began
            row = rows[generation]
            row['collections'] += 1
            row['wall_seconds'] += seconds
            row['max_wall_seconds'] = max(row['max_wall_seconds'], seconds)
            row['collected'] += info['collected']
            row['uncollectable'] += info['uncollectable']

    enabled, thresholds, callbacks_before = gc.isenabled(), gc.get_threshold(), len(gc.callbacks)
    before = gc.get_stats()
    records = credits = None
    error = None
    gc.callbacks.append(observe)
    cpu_began = time.process_time()
    began = time.perf_counter()
    active = True
    try:
        records, credits = japanese_sources.load_sources(SOURCES)
    except BaseException as exc:
        error = {'type': type(exc).__name__, 'message': str(exc)}
        raise
    finally:
        active = False
        elapsed = time.perf_counter() - began
        cpu_elapsed = time.process_time() - cpu_began
        gc.callbacks.remove(observe)
        after = gc.get_stats()
        deltas = [{key: after[generation][key] - before[generation][key] for key in before[generation]}
                  for generation in range(3)]
        policy_unchanged = (gc.isenabled() == enabled and gc.get_threshold() == thresholds
                            and len(gc.callbacks) == callbacks_before)
        report = {'schema': 1, 'scope': 'One additional authorized normal load_sources GC diagnostic, without cProfile. GC enabled/threshold policy unchanged; no forced collect, disable, freeze, candidate A/B, or full build.',
                  **provenance, 'normal_return': error is None, 'error': error,
                  'load_call_wall_seconds': elapsed, 'load_call_process_cpu_seconds': cpu_elapsed,
                  'maximum_self_rss_kib_through_load': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                  'records': len(records) if records is not None else None,
                  'credits': len(credits) if credits is not None else None,
                  'gc_enabled': enabled, 'gc_threshold': thresholds, 'gc_policy_unchanged': policy_unchanged,
                  'gc_get_stats_before': before, 'gc_get_stats_after': after, 'gc_get_stats_delta': deltas,
                  'gc_observed_by_generation': rows,
                  'gc_total_observed_wall_seconds': sum(row['wall_seconds'] for row in rows.values()),
                  'gc_collection_counts_match_get_stats': all(rows[g]['collections'] == deltas[g]['collections'] for g in range(3)),
                  'callback_errors': callback_errors, 'unfinished_gc_starts': starts,
                  'limitations': ['Observational callbacks add small instrumentation overhead; this is diagnostic, not a candidate speedup test.',
                                  'GC callback wall intervals are already contained in load_call_wall_seconds and must not be added again.',
                                  'Pinned archives were hashed before this load and are expected to be in filesystem cache.',
                                  'No aggregate records digest is compared with the audit sequential-row digest; this receipt binds genuine source hashes and normal output counts only.']}
        # Persist all requested GC data before any optional output proof work.
        durable_new(receipt, report)
    require(not callback_errors and not starts and policy_unchanged, 'GC observation/configuration changed')
    summary = {'status': 'PASS', 'wall_seconds': elapsed, 'cpu_seconds': cpu_elapsed,
               'records': len(records), 'record_sources': dict(Counter(row['source'] for row in records)),
               'credits': len(credits), 'credit_ids': [row['id'] for row in credits],
               'gc': rows, 'gc_wall_seconds': report['gc_total_observed_wall_seconds'],
               'gc_fraction_of_call_wall': report['gc_total_observed_wall_seconds'] / elapsed,
               'collection_counts_match_get_stats': report['gc_collection_counts_match_get_stats'],
               'receipt': file_info(receipt)}
    durable_new(ROOT / 'source-loader-gc-summary.json', summary)
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
