#!/usr/bin/env python3
"""One profiled baseline source load; diagnostics only, never a speedup trial."""
import cProfile
from collections import Counter
import gc
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import pstats
import resource
import subprocess
import sys
import time

ROOT = Path('/workspace/scratch/d0bca42b954a/ci-round3')
REPO = Path('/workspace/scratch/d0bca42b954a/vocab-ci-round3-baseline')
COMMIT = '943b16d5baf342704b1cd9aa3627f82f2d770bde'
SOURCES = Path('/workspace/scratch/83b9237bce6f/ci-opt-work/sources/japanese')
CPUS = {0, 1, 2, 3}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def file_info(path):
    require(path.is_file() and not path.is_symlink(), 'not a regular input: ' + str(path))
    with path.open('rb') as stream:
        return {'bytes': path.stat().st_size, 'sha256': hashlib.file_digest(stream, 'sha256').hexdigest()}


def digest(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def main():
    output = {suffix: ROOT / ('source-loader-profile.' + suffix) for suffix in ('pstats', 'json', 'txt')}
    require(all(not path.exists() for path in output.values()), 'profile output exists; do not repeat this measurement')
    require(subprocess.check_output(['git', '-C', str(REPO), 'rev-parse', 'HEAD'], text=True).strip() == COMMIT,
            'baseline commit changed')
    require(not subprocess.check_output(['git', '-C', str(REPO), 'status', '--porcelain'], text=True).strip(),
            'baseline worktree is not clean')
    require(CPUS <= os.sched_getaffinity(0), 'four-CPU affinity unavailable')
    os.sched_setaffinity(0, CPUS)
    require(set(os.sched_getaffinity(0)) == CPUS, 'four-CPU affinity did not take effect')
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(REPO))
    from scripts import japanese_sources
    source_code = file_info(REPO / 'scripts/japanese_sources.py')
    lock_code = file_info(REPO / 'scripts/japanese-source-lock.json')
    lock = japanese_sources.load_lock()
    source_stat = {row['filename']: (SOURCES / row['filename']).stat().st_size for row in lock['files']}
    require(all(source_stat[row['filename']] == row['bytes'] for row in lock['files']), 'source size changed')
    gc_before = gc.get_stats()
    gc_enabled = gc.isenabled()
    gc_threshold = gc.get_threshold()
    callback_count_before = len(gc.callbacks)
    collections = {generation: {'collections': 0, 'wall_seconds': 0.0, 'collected': 0,
                                'uncollectable': 0} for generation in range(3)}
    starts = {}
    callback_errors = []
    active = False

    def gc_timing(phase, info):
        now = time.perf_counter()
        if not active:
            return
        generation = info['generation']
        if phase == 'start':
            if generation in starts:
                callback_errors.append('overlapping collection generation ' + str(generation))
            starts[generation] = now
        elif phase == 'stop':
            begin = starts.pop(generation, None)
            if begin is None:
                callback_errors.append('collection stopped without start generation ' + str(generation))
                return
            row = collections[generation]
            row['collections'] += 1
            row['wall_seconds'] += now - begin
            row['collected'] += info['collected']
            row['uncollectable'] += info['uncollectable']

    profiler = cProfile.Profile()
    gc.callbacks.append(gc_timing)
    cpu_before = time.process_time()
    began = time.perf_counter()
    active = True
    profiler.enable()
    try:
        records, credits = japanese_sources.load_sources(SOURCES)
    finally:
        profiler.disable()
        active = False
        elapsed = time.perf_counter() - began
        cpu_elapsed = time.process_time() - cpu_before
        gc.callbacks.remove(gc_timing)
    gc_after = gc.get_stats()
    gc_scope_peak_rss_kib = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    require(not starts and not callback_errors, 'incomplete GC observation: ' + str(callback_errors))
    require(gc.isenabled() == gc_enabled and gc.get_threshold() == gc_threshold
            and len(gc.callbacks) == callback_count_before, 'GC policy/callback configuration changed')
    profiler.dump_stats(str(output['pstats']))
    stats = pstats.Stats(profiler)
    functions = []
    for (filename, line, name), (primitive, total, own, cumulative, callers) in stats.stats.items():
        functions.append({'file': filename, 'line': line, 'function': name,
                          'primitive_calls': primitive, 'total_calls': total,
                          'self_seconds': own, 'cumulative_seconds': cumulative})
    selected_names = {'load_sources', '_load', '_verify_file', '_read_tar', '_read_lmf', '_text',
                      '_normal_text', '_reading', '_wordnet_pairs', 'canonical_hash',
                      '_english_index', '_wordnet_records', '_handbook_records'}
    selected = {row['function']: row for row in functions
                if row['file'] == str(REPO / 'scripts/japanese_sources.py')
                and row['function'] in selected_names}
    require(set(selected) == selected_names and selected['load_sources']['total_calls'] == 1,
            'unexpected source profile scope')
    compression = [row for row in functions if any(token in row['function'].lower()
                    for token in ('decompress', 'compress')) or row['file'].endswith(('/lzma.py', '/_compression.py'))]
    source_files = {}
    for row in lock['files']:
        source_files[row['filename']] = file_info(SOURCES / row['filename'])
        require(source_files[row['filename']] == {key: row[key] for key in ('bytes', 'sha256')}, 'source identity changed')
    # These output digests are outside the profiled call and do not load sources again.
    records_proof, credits_proof = digest(records), digest(credits)
    seed = json.loads((ROOT / 'seed/receipts/local-candidate-proof.json').read_text())
    require(records_proof['sha256'] == seed['japanese_verification']['source_records_sha256'],
            'source records differ from normal full independent local audit')
    require(file_info(REPO / 'scripts/japanese_sources.py') == source_code
            and file_info(REPO / 'scripts/japanese-source-lock.json') == lock_code, 'source code/lock changed')
    gc_deltas = [{key: gc_after[generation][key] - gc_before[generation][key] for key in gc_before[generation]}
                 for generation in range(3)]
    phase_keys = ('_verify_file', '_read_tar', '_read_lmf', '_english_index', '_wordnet_records', '_handbook_records')
    sequential = {key: selected[key]['cumulative_seconds'] for key in phase_keys}
    sequential['other_loader_time'] = selected['load_sources']['cumulative_seconds'] - sum(sequential.values())
    report = {'schema': 1, 'scope': 'One cProfile diagnostic load_sources call on immutable baseline. No source edits, build, A/B, GC-policy modification, or performance gain claim.',
              'repo': str(REPO), 'commit': COMMIT, 'source_directory': str(SOURCES),
              'driver': file_info(Path(__file__)), 'source_code': source_code, 'source_lock': lock_code,
              'source_files': source_files, 'python': sys.version, 'platform': platform.platform(),
              'affinity': sorted(os.sched_getaffinity(0)), 'profiled_call_wall_seconds': elapsed,
              'profiled_call_process_cpu_seconds': cpu_elapsed, 'profile_self_time_total_seconds': stats.total_tt,
              'maximum_self_rss_kib_through_profile': gc_scope_peak_rss_kib,
              'records': len(records), 'record_sources': dict(Counter(row['source'] for row in records)),
              'credits': len(credits), 'credit_ids': [row['id'] for row in credits],
              'records_canonical_proof': records_proof, 'credits_canonical_proof': credits_proof,
              'source_records_equal_normal_local_audit': True,
              'selected_functions': selected, 'sequential_loader_cumulative_seconds': sequential,
              'compression_functions': sorted(compression, key=lambda row: row['cumulative_seconds'], reverse=True),
              'top_cumulative': sorted(functions, key=lambda row: row['cumulative_seconds'], reverse=True)[:50],
              'top_self': sorted(functions, key=lambda row: row['self_seconds'], reverse=True)[:50],
              'gc': {'enabled': gc_enabled, 'threshold': gc_threshold, 'get_stats_before': gc_before,
                     'get_stats_after': gc_after, 'get_stats_delta': gc_deltas,
                     'observed_by_generation': collections,
                     'observed_collection_wall_seconds': sum(row['wall_seconds'] for row in collections.values()),
                     'scope': 'Normal collection policy unchanged. Callback start-to-stop wall inside the sole load_sources invocation; nested in function timings, not extra time. Both cProfile and callbacks impose instrumentation overhead.'},
              'limitations': ['cProfile absolute timing is instrumented and is not comparable to unprofiled 14-second source_loading or a CI speedup.',
                              'Cumulative function times include callees; selected _text/_wordnet_pairs/canonical_hash values are nested, not additive to _read_lmf/_wordnet_records.',
                              'lxml C iterator/parser work may be attributed to caller self time; _read_lmf self is not purely Python object construction.',
                              'GC timing is included in surrounding function timing and cannot be added to phase totals.',
                              'This one warmed-filesystem local diagnostic does not establish hosted runner CPU or I/O behavior.']}
    output['json'].write_text(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + '\n')
    text = io.StringIO()
    text.write('ONE DIAGNOSTIC PROFILE; NO SPEEDUP CLAIM\n')
    text.write(json.dumps({key: report[key] for key in ('commit', 'affinity', 'profiled_call_wall_seconds', 'profiled_call_process_cpu_seconds', 'records', 'credits')}, indent=2) + '\n\n')
    pstats.Stats(profiler, stream=text).sort_stats('cumulative').print_stats(50)
    pstats.Stats(profiler, stream=text).sort_stats('tottime').print_stats(50)
    output['txt'].write_text(text.getvalue())
    print(json.dumps({'status': 'PASS', 'profiled_call_wall_seconds': elapsed,
                      'process_cpu_seconds': cpu_elapsed, 'records': len(records), 'credits': len(credits),
                      'gc': collections, 'sequential': sequential,
                      'outputs': {key: str(path) for key, path in output.items()}}, indent=2))


if __name__ == '__main__':
    main()
