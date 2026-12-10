#!/usr/bin/env python3
"""Controlled local JSON recovery screening; never a hosted-CI performance claim.

prepare performs one normal, untimed-as-a-speedup JSON seed build.  Published
PR81 evidence authenticates source/body contents, while the real local runtime
and its catalog version remain intact.  Trials compare complete local proofs.
"""

import argparse
import hashlib
import importlib.util
import inspect
import json
import os
from pathlib import Path
import platform
import re
import resource
import shutil
import signal
import stat
import subprocess
import sys
import time
from types import SimpleNamespace

ROOT = Path('/workspace/scratch/d0bca42b954a/ci-round3')
BASELINE = Path('/workspace/scratch/d0bca42b954a/vocab-ci-round3-baseline')
CANDIDATE = Path('/workspace/scratch/d0bca42b954a/vocab-db')
BASELINE_COMMIT = '943b16d5baf342704b1cd9aa3627f82f2d770bde'
SOURCE_ROOT = Path('/workspace/scratch/83b9237bce6f/ci-opt-work/sources')
OLD_STATE = Path('/workspace/scratch/83b9237bce6f/ci-opt-work/local-stages/state')
OLD_REFERENCE_SHA = 'aa125d7a464ad50e031acb805bf82bbd2b9f4102f6db3c5c8f09542fd595b743'
PUBLISHED_COLD = Path('/workspace/scratch/d0bca42b954a/ci-round2/hosted/pr81-production-build-comparison/cold.json')
PUBLISHED_COLD_SHA = '58e3b920a5a286f59bd871f4e0b414c4d1518e0f43778aabdf6b2d83de68b9b9'
PRODUCER = '82adc557eea10a184da111e46407309b9cbeb192b800a6f8a5a4987b0a3be24e'
SEED_EXECUTION = 'local-round3-real-seed-20261210'
GIB = 1024 ** 3
SEED_MIN_FREE = int(2.5 * GIB)
TRIAL_MIN_FREE = 3 * GIB
RUN_FREE_RESERVE = 512 * 1024 ** 2
CPUS = {0, 1, 2, 3}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def file_info(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink(), 'not a regular file: ' + str(path))
    with path.open('rb') as stream:
        return {'bytes': path.stat().st_size, 'sha256': hashlib.file_digest(stream, 'sha256').hexdigest()}


def write_new(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n')


def read_bound(path, expected_sha):
    raw = Path(path).read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected_sha, 'record SHA mismatch: ' + str(path))
    return json.loads(raw)


def git(repo, *args):
    return subprocess.check_output(['git', '-C', str(repo), *args], text=True).strip()


def environment():
    models = sorted({line.split(':', 1)[1].strip() for line in Path('/proc/cpuinfo').read_text().splitlines()
                     if line.startswith('model name')})
    mem = {line.split(':', 1)[0]: line.split(':', 1)[1].strip()
           for line in Path('/proc/meminfo').read_text().splitlines()
           if line.startswith(('MemTotal:', 'MemAvailable:', 'SwapTotal:'))}
    return {'python': sys.version, 'executable': sys.executable, 'platform': platform.platform(),
            'cpu_models': models, 'logical_cpus': os.cpu_count(), 'affinity': sorted(os.sched_getaffinity(0)),
            'memory': mem, 'load_average': os.getloadavg(), 'free_disk_bytes': shutil.disk_usage(ROOT).free}


def fixed_affinity():
    require(CPUS <= os.sched_getaffinity(0), 'required four-CPU affinity is unavailable')
    os.sched_setaffinity(0, CPUS)
    require(set(os.sched_getaffinity(0)) == CPUS, 'four-CPU affinity did not take effect')


def space_required(amount):
    free = shutil.disk_usage(ROOT).free
    require(free >= amount, f'insufficient free space: {free} bytes, need {amount}')
    return free


def load_benchmark(repo):
    repo = Path(repo).resolve()
    sys.dont_write_bytecode = True
    sys.path[:0] = [str(repo), str(repo / 'benchmarks')]
    spec = importlib.util.spec_from_file_location('controlled_data_build', repo / 'benchmarks/data-build-performance.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def build_args(repo, work, execution, *, stage=None, overlap=False):
    return SimpleNamespace(candidate=Path(repo), candidate_producer=PRODUCER,
                           source=SOURCE_ROOT / 'edrdg-pair', tomoshi=SOURCE_ROOT / 'tomoshi.db',
                           frozen_lock=Path(repo) / 'ci/frozen-source-pair.json',
                           japanese_sources=SOURCE_ROOT / 'japanese', audit_workers=2,
                           execution_id=execution, work=Path(work), stage=stage,
                           overlap_cache_audits=overlap)


def published(bench):
    record = bench.read_record(PUBLISHED_COLD, PUBLISHED_COLD_SHA)
    require(record['kind'] == 'cold-pair' and record['context']['candidate_producer'] == PRODUCER,
            'unexpected published cold reference')
    require(record['runs']['candidate']['evidence']['public_manifest']['version'] == 'f48927e913e1f8181703',
            'unexpected published catalog version')
    return record


def check_sources(repo):
    lock = json.loads((Path(repo) / 'scripts/japanese-source-lock.json').read_text())
    files = {}
    for item in lock['files']:
        name = item['filename']
        require(Path(name).name == name, 'unsafe source name')
        actual = file_info(SOURCE_ROOT / 'japanese' / name)
        require(actual == {key: item[key] for key in ('bytes', 'sha256')}, 'Japanese source mismatch: ' + name)
        files[name] = actual
    return files


def body_files(evidence, field):
    prefix = evidence['public_manifest']['version'] + '/'
    rows = evidence[field]
    require('manifest.json' in rows and all(name == 'manifest.json' or name.startswith(prefix) for name in rows),
            'unexpected public file path')
    return {name[len(prefix):]: value for name, value in rows.items() if name != 'manifest.json'}


def compare_published(local, remote):
    """Keep original evidence; compare only the explicitly authorized boundary."""
    checks = {}
    for field in ('public_files', 'public_files_normalized'):
        checks[field + '_all_bodies_equal'] = body_files(local, field) == body_files(remote, field)
    def manifest(value):
        return {key: child for key, child in value['public_manifest'].items() if key not in ('version', 'bytes')}
    checks['manifest_excluding_version_and_derived_bytes_equal'] = manifest(local) == manifest(remote)
    fields = ('master', 'examples', 'chinese_sidecar', 'chinese_sidecar_normalized',
              'master_counts', 'example_counts', 'translation_statuses', 'note_statuses')
    for field in fields:
        checks['database_content_' + field] = local[field] == remote[field]
    require(all(checks.values()), 'local seed differs from published content: ' + str(checks))
    return {'checks': checks, 'payload_file_count': len(body_files(local, 'public_files')),
            'local_version': local['public_manifest']['version'], 'published_version': remote['public_manifest']['version'],
            'local_manifest_file': local['public_files']['manifest.json'],
            'published_manifest_file': remote['public_files']['manifest.json'],
            'local_complete_evidence_sha256': digest(local), 'published_complete_evidence_sha256': digest(remote),
            'scope': 'All actual and normalized public body files: exact byte counts and SHA-256 after removing only each version directory prefix. Manifest fields except version/derived bytes and all listed database content fields match. Complete audit proofs remain unmodified and are compared exactly only within this local runtime.'}


def independent_copy(source, destination, expected, inventory):
    source, destination = Path(source), Path(destination)
    require(not destination.exists() and not destination.is_symlink(), 'copy destination exists')
    require(not destination.resolve().is_relative_to(source.resolve()) and
            not source.resolve().is_relative_to(destination.resolve()), 'overlapping copy paths')
    require(inventory(source) == expected, 'source cache inventory changed')
    shutil.copytree(source, destination, symlinks=True, copy_function=shutil.copy2)
    require(inventory(destination) == expected, 'copied cache differs')
    for name in expected:
        before, after = (source / name).lstat(), (destination / name).lstat()
        require(stat.S_ISREG(before.st_mode) and stat.S_ISREG(after.st_mode)
                and not os.path.samestat(before, after) and after.st_nlink == 1,
                'cache copies must be independent regular files')
    for path in [destination, *destination.rglob('*')]:
        if path.is_dir():
            path.chmod(0o700)
        else:
            require(path.is_file() and not path.is_symlink(), 'unsafe copied path')
            path.chmod(0o600)


def make_read_only(root):
    root = Path(root)
    for path in root.rglob('*'):
        require(not path.is_symlink(), 'refusing to seal symlink')
        path.chmod(0o500 if path.is_dir() else 0o400)
    root.chmod(0o500)


def prepare_worker():
    fixed_affinity()
    require(git(BASELINE, 'rev-parse', 'HEAD') == BASELINE_COMMIT and not git(BASELINE, 'status', '--porcelain'),
            'frozen baseline checkout changed')
    bench = load_benchmark(BASELINE)
    from scripts.layer_cache import LayerCache
    from ci import cache_snapshot
    seed = ROOT / 'seed'
    require(not seed.exists() and not seed.is_symlink(), 'seed must be new')
    start_free = space_required(SEED_MIN_FREE)
    accepted = published(bench)
    args = build_args(BASELINE, seed / 'work', SEED_EXECUTION)
    context = bench.input_context(args, include_baseline=False)
    require(context['code']['producer_inputs_sha256'] == accepted['context']['code']['producer_inputs_sha256'],
            'local production inputs differ from PR81')
    sources = check_sources(BASELINE)
    original_reference = bench.read_record(OLD_STATE / 'reference.json', OLD_REFERENCE_SHA)
    original_files = original_reference['cache_files']
    bench.verify_cache_description(original_files)
    require(bench.cache_inventory(OLD_STATE / 'layers') == original_files, 'original DB cache receipt mismatch')
    seed.mkdir()
    receipts = seed / 'receipts'
    receipts.mkdir()
    independent_copy(OLD_STATE / 'layers', seed / 'layers', original_files, bench.cache_inventory)
    cache = LayerCache(seed / 'layers', args.source, args.tomoshi)
    hits = {kind: cache.load(kind, bench.ENTRIES) is not None for kind in ('master', 'examples', 'chinese')}
    require(all(hits.values()), 'copied DB cache needs a real rebuild; no relabeling is permitted: ' + str(hits))
    write_new(receipts / 'preflight.json', {'scope': 'Untimed local seed preparation; not A/B or hosted performance evidence',
              'environment': environment(), 'free_disk_before_bytes': start_free, 'baseline_commit': BASELINE_COMMIT,
              'producer': PRODUCER, 'context': context, 'source_files': sources, 'original_db_reference_sha256': OLD_REFERENCE_SHA,
              'db_cache_files': original_files, 'db_cache_identity_and_integrity_hits': hits,
              'published_cold_sha256': PUBLISHED_COLD_SHA, 'published_runtime': accepted['context']['runtime']})
    print('Verified and independently copied all three DB layers; starting one normal cache-empty JSON seed.', flush=True)
    records, cache_bytes = bench.json_builds(args, seed / 'layers', None, context, ('json-seed',),
                                           cores=seed / 'export-core', pending=True)
    result = records['json-seed']
    comparison = compare_published(result['evidence'], accepted['runs']['candidate']['evidence'])
    require(result['layer_reuse'] == {'master': True, 'examples': True, 'chinese': True}
            and result['export_cache_reuse'] is False, 'seed cache reuse contract changed')
    require(bench.cache_inventory(seed / 'layers') == original_files, 'seed build changed DB cache')
    key = result['export_cache_key']
    core_files = cache_snapshot.inventory(seed / 'export-core', key)
    require(cache_bytes == sum(value['bytes'] for value in core_files.values()), 'JSON seed byte count differs')
    require(bench.code_identity(BASELINE) == context['code'] and check_sources(BASELINE) == sources,
            'code or pinned sources changed during seed preparation')
    require(bench.cache_inventory(OLD_STATE / 'layers') == original_files, 'original DB cache changed')
    write_new(receipts / 'seed-result.json', result)
    write_new(receipts / 'local-candidate-proof.json', result['evidence'])
    write_new(receipts / 'published-body-comparison.json', comparison)
    record = {'schema': 1, 'kind': 'controlled-local-json-seed', 'publication_eligible': False,
              'scope': 'Real local-runtime production seed, full independent audits retained. Local exact A/B reference only; not a fabricated hosted stage receipt.',
              'baseline_commit': BASELINE_COMMIT, 'context': context, 'producer': PRODUCER,
              'local_version': result['evidence']['public_manifest']['version'],
              'published_cold_sha256': PUBLISHED_COLD_SHA, 'source_files': sources,
              'db_files': original_files, 'core_key': key, 'core_files': core_files,
              'local_candidate_file': file_info(receipts / 'local-candidate-proof.json'),
              'local_candidate_evidence_sha256': digest(result['evidence']),
              'seed_result_file': file_info(receipts / 'seed-result.json'),
              'published_body_comparison_file': file_info(receipts / 'published-body-comparison.json'),
              'cache_bytes': {'db': sum(value['bytes'] for value in original_files.values()), 'json': cache_bytes},
              'free_disk_after_bytes': shutil.disk_usage(ROOT).free}
    write_new(receipts / 'seed.json', record)
    write_new(ROOT / 'seed-receipt-sha.json', file_info(receipts / 'seed.json'))
    require(not any((seed / 'work').iterdir()), 'normal invoke did not clean its temporary build')
    (seed / 'work').rmdir()
    make_read_only(seed)
    print(json.dumps({'status': 'PASS', 'local_version': record['local_version'],
                      'published_body_files_equal': comparison['payload_file_count'],
                      'cache_bytes': record['cache_bytes'], 'free_disk_after_bytes': record['free_disk_after_bytes']}), flush=True)


def process_table():
    processes = {}
    for path in Path('/proc').iterdir():
        if not path.name.isdigit():
            continue
        try:
            fields = (path / 'stat').read_text().rsplit(')', 1)[1].split()
            processes[int(path.name)] = {'ppid': int(fields[1]), 'pgrp': int(fields[2]),
                                         'start': int(fields[19]), 'rss_pages': int(fields[21])}
        except (OSError, ValueError, IndexError):
            continue
    return processes


def descendants(pid, processes):
    selected = {pid} if pid in processes else set()
    while True:
        extra = {child for child, row in processes.items() if row['ppid'] in selected}
        if extra <= selected:
            break
        selected.update(extra)
    return {child: processes[child] for child in selected}


def stop_worker(process, observed):
    """Let the pipeline supervisor clean its sessions, then reap known groups."""
    previous = {sig: signal.signal(sig, signal.SIG_IGN) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        observed.update(descendants(process.pid, process_table()))
        if process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        current = process_table()
        observed.update(descendants(process.pid, current))
        groups = {row['pgrp'] for pid, row in observed.items()
                  if pid in current and current[pid]['start'] == row['start']
                  and current[pid]['pgrp'] == row['pgrp'] and row['pgrp'] != os.getpgrp()}
        for group in groups:
            try:
                os.killpg(group, signal.SIGKILL)
            except ProcessLookupError:
                pass
        if process.poll() is None:
            process.wait(timeout=5)
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def launch_worker(mode, *, label, extra=(), minimum_free, timeout=1800, phase_path=None):
    ROOT.mkdir(parents=True, exist_ok=True)
    space_required(minimum_free)
    log_path = ROOT / (label + '.log')
    require(not log_path.exists(), 'log already exists: ' + str(log_path))
    started = time.perf_counter()
    peak, count, samples, minimum = 0, 0, 0, shutil.disk_usage(ROOT).free
    measurement_peak, measurement_samples = 0, 0
    observed = {}
    command = [sys.executable, str(Path(__file__).resolve()), mode, *extra]
    process = None
    def terminate(signum, _frame):
        raise SystemExit(128 + signum)
    previous_term = signal.signal(signal.SIGTERM, terminate)
    try:
        with log_path.open('x', encoding='utf-8') as log:
            previous_mask = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT, signal.SIGTERM})
            try:
                process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
                                           env={**os.environ, 'PYTHONHASHSEED': '0', 'PYTHONDONTWRITEBYTECODE': '1'})
            finally:
                signal.pthread_sigmask(signal.SIG_SETMASK, previous_mask)
            while process.poll() is None:
                selected = descendants(process.pid, process_table())
                observed.update(selected)
                rss = sum(row['rss_pages'] for row in selected.values()) * os.sysconf('SC_PAGE_SIZE')
                live = len(selected)
                peak, count, samples = max(peak, rss), max(count, live), samples + 1
                if phase_path is not None and phase_path.exists():
                    # Each one-byte state write is completed outside the timed call.
                    if phase_path.read_text() == '1':
                        measurement_peak = max(measurement_peak, rss)
                        measurement_samples += 1
                minimum = min(minimum, shutil.disk_usage(ROOT).free)
                require(minimum >= RUN_FREE_RESERVE, 'free disk fell below the 512MiB safety reserve')
                require(time.perf_counter() - started <= timeout, 'worker exceeded fixed timeout')
                time.sleep(0.25)
            require(time.perf_counter() - started <= timeout, 'worker finished after its fixed timeout')
            require(process.returncode == 0, f'{label} failed with exit code {process.returncode}; see {log_path}')
    except BaseException:
        if process is not None:
            stop_worker(process, observed)
        raise
    finally:
        signal.signal(signal.SIGTERM, previous_term)
    metrics = {'label': label, 'subprocess_wall_seconds': time.perf_counter() - started,
               'sampled_process_tree_peak_rss_bytes': peak, 'maximum_live_processes': count,
               'rss_samples': samples, 'sample_interval_seconds': 0.25,
               'rss_scope': 'Sum of live descendant-process RSS, including shared pages per process; sampled lower bound, not PSS.',
               'minimum_free_disk_bytes': minimum, 'log': str(log_path)}
    if phase_path is not None:
        require(measurement_samples > 0, 'no samples captured during the recovery call')
        metrics.update({'recovery_call_sampled_peak_rss_bytes': measurement_peak,
                        'recovery_call_rss_samples': measurement_samples})
    write_new(ROOT / (label + '-controller.json'), metrics)
    return metrics


def validate_seed(bench):
    seed = ROOT / 'seed'
    pointer = json.loads((ROOT / 'seed-receipt-sha.json').read_text())
    require(file_info(seed / 'receipts/seed.json') == pointer, 'seed receipt binding changed')
    record = read_bound(seed / 'receipts/seed.json', pointer['sha256'])
    require(record['kind'] == 'controlled-local-json-seed' and record['publication_eligible'] is False
            and record['baseline_commit'] == BASELINE_COMMIT and record['producer'] == PRODUCER,
            'unexpected local seed identity')
    proof_path = seed / 'receipts/local-candidate-proof.json'
    result_path = seed / 'receipts/seed-result.json'
    require(file_info(proof_path) == record['local_candidate_file']
            and file_info(result_path) == record['seed_result_file'], 'seed proof/result file changed')
    proof = read_bound(proof_path, record['local_candidate_file']['sha256'])
    result = read_bound(result_path, record['seed_result_file']['sha256'])
    require(encoded(proof) == encoded(result['evidence'])
            and digest(proof) == record['local_candidate_evidence_sha256'], 'seed full proof changed')
    bench.verify_result('json-seed', result, None, record['context'], compare_candidate=False)
    for path in [seed, *seed.rglob('*')]:
        require(not path.is_symlink() and not path.stat().st_mode & 0o222, 'seed is no longer read-only')
    return record, proof


def cpu_usage():
    own, children = resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)
    return {'self_user_seconds': own.ru_utime, 'self_system_seconds': own.ru_stime,
            'children_user_seconds': children.ru_utime, 'children_system_seconds': children.ru_stime}


def trial_worker(label, position, variant, stage):
    fixed_affinity()
    require(variant in ('serial', 'overlap'), 'unknown trial variant')
    require(git(BASELINE, 'rev-parse', 'HEAD') == BASELINE_COMMIT and not git(BASELINE, 'status', '--porcelain'),
            'frozen baseline changed')
    repo = BASELINE if variant == 'serial' else CANDIDATE
    bench = load_benchmark(repo)
    from ci import cache_snapshot
    seed, candidate = validate_seed(bench)
    trial = ROOT / 'trials' / label / (str(position) + '-' + variant)
    require(not trial.exists() and not trial.is_symlink(), 'trial directory already exists')
    before_free = space_required(TRIAL_MIN_FREE)
    trial.mkdir()
    private, work = trial / 'private', trial / 'work'
    private.mkdir()
    args = build_args(repo, work, 'local-round3-' + label + '-' + str(position),
                      stage=stage, overlap=variant == 'overlap')
    context = bench.input_context(args, include_baseline=False)
    seed_context = seed['context']
    stable_fields = ('candidate_producer', 'baseline_commit', 'created', 'sources',
                     'tomoshi_sha256', 'runtime', 'audit_workers')
    require(all(encoded(context[key]) == encoded(seed_context[key]) for key in stable_fields),
            'trial runtime/source/worker context differs from the normal local seed')
    for field in ('producer_inputs_sha256', 'ci_helpers', 'frozen_lock'):
        require(context['code'][field] == seed_context['code'][field], 'trial production/cache code differs: ' + field)
    for name, info in seed_context['code']['benchmarks'].items():
        if name != 'data-build-performance.py':
            require(context['code']['benchmarks'].get(name) == info, 'an independent audit changed: ' + name)
    require(check_sources(repo) == seed['source_files'], 'pinned Japanese sources changed')
    if variant == 'serial':
        require(context['code'] == seed_context['code'], 'serial benchmark differs from seed baseline')
    else:
        function = bench.json_builds if stage == 'json-recovery' else bench.db_builds
        require('overlap' in inspect.signature(function).parameters, 'candidate has no explicit overlap API')
    layers, cores = private / 'layers', private / 'export-core'
    independent_copy(ROOT / 'seed/layers', layers, seed['db_files'], bench.cache_inventory)
    if stage == 'json-recovery':
        independent_copy(ROOT / 'seed/export-core', cores, seed['core_files'],
                         lambda path: cache_snapshot.inventory(path, seed['core_key']))
    code_before, driver_before = context['code'], file_info(Path(__file__))
    preflight = {'label': label, 'position': position, 'variant': variant, 'stage': stage,
                 'repo': str(repo), 'git_head': git(repo, 'rev-parse', 'HEAD'),
                 'environment': environment(), 'context': context, 'driver': driver_before,
                 'seed_receipt': file_info(ROOT / 'seed/receipts/seed.json'),
                 'expected_complete_evidence_sha256': seed['local_candidate_evidence_sha256'],
                 'free_disk_before_bytes': before_free, 'private_layers': str(layers),
                 'private_core': str(cores) if stage == 'json-recovery' else None,
                 'scope': 'Same-host local screening only. Full independent per-scenario proof equality uses the genuine local seed; no hosted-runtime proof is relabeled.'}
    write_new(trial / 'preflight.json', preflight)
    phase = trial / 'measure.phase'
    phase.write_text('1')
    cpu_start = cpu_usage()
    started = time.perf_counter()
    if stage == 'json-recovery':
        options = {'cores': cores, 'expected_key': seed['core_key']}
        if variant == 'overlap':
            options['overlap'] = True
        records, _ = bench.json_builds(args, layers, candidate, context,
                                      ('json-missing', 'json-corrupt'), **options)
    else:
        options = {'overlap': True} if variant == 'overlap' else {}
        records = bench.db_builds(args, layers, candidate, context, ('db-warm', 'db-partial'), **options)
    elapsed = time.perf_counter() - started
    cpu_end = cpu_usage()
    phase.write_text('0')
    cpu = {key: cpu_end[key] - cpu_start[key] for key in cpu_start}
    for name, result in records.items():
        bench.verify_result(name, result, candidate, context)
        require(encoded(result['evidence']) == encoded(candidate), 'complete local proof differs: ' + name)
        require(('scenario_pipeline' in result) is (variant == 'overlap'), 'unexpected pipeline diagnostic scope')
    require(bench.cache_inventory(layers) == seed['db_files'], 'repaired final DB inventory differs from seed')
    if stage == 'json-recovery':
        require(cache_snapshot.inventory(cores, seed['core_key']) == seed['core_files'],
                'repaired final JSON inventory differs from seed')
    require(bench.cache_inventory(ROOT / 'seed/layers') == seed['db_files'], 'read-only seed DB changed')
    require(cache_snapshot.inventory(ROOT / 'seed/export-core', seed['core_key']) == seed['core_files'],
            'read-only seed core changed')
    require(bench.code_identity(repo) == code_before and file_info(Path(__file__)) == driver_before,
            'benchmark/producer/driver changed during the trial')
    require(check_sources(repo) == seed['source_files'], 'Japanese sources changed during trial')
    require(work.is_dir() and not work.is_symlink() and not any(work.iterdir()),
            'normal benchmark did not clean its successful private build work')
    metrics = {'schema': 1, 'publication_eligible': False, 'label': label, 'variant': variant, 'stage': stage,
               'call_wall_seconds': elapsed, 'cpu_seconds': cpu, 'total_cpu_seconds': sum(cpu.values()),
               'average_cpu_cores_used': sum(cpu.values()) / elapsed,
               'wall_scope': 'The complete normal json_builds/db_builds call, including fault injection, all production builds/audits, result reading, verification and private per-scenario workspace cleanup. Preflight inventories/copies and driver postchecks are outside this interval.',
               'cpu_scope': 'RUSAGE_SELF plus waited descendant RUSAGE_CHILDREN deltas around the same call; not an independent physical-CPU or host-capacity measurement.',
               'complete_evidence_sha256': seed['local_candidate_evidence_sha256'],
               'full_proofs_equal_local_seed': True, 'final_cache_inventories_equal_seed': True,
               'runtime': context['runtime'], 'code': context['code'], 'driver': driver_before,
               'all_results': records}
    write_new(trial / 'result.json', metrics)
    # These paths were exclusively created above, after independent-inode copies.
    # Never remove the seed, source, previous rounds, or any failed trial state.
    require(private.parent == trial and private.name == 'private' and not private.is_symlink(), 'unsafe cleanup path')
    shutil.rmtree(private)
    work.rmdir()
    write_new(trial / 'cleanup.json', {'private_state_removed': True, 'empty_work_removed': True,
                                      'remaining_free_bytes': shutil.disk_usage(ROOT).free})
    print(json.dumps({'status': 'PASS', 'variant': variant, 'stage': stage,
                      'call_wall_seconds': elapsed, 'total_cpu_seconds': sum(cpu.values()),
                      'average_cpu_cores_used': sum(cpu.values()) / elapsed,
                      'complete_evidence_sha256': seed['local_candidate_evidence_sha256']}), flush=True)


def pair_controller(label, order, stage):
    require(re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}', label) is not None, 'unsafe trial label')
    location = ROOT / 'trials' / label
    require(not location.exists() and not location.is_symlink(), 'pair label already exists')
    space_required(TRIAL_MIN_FREE)
    variants = ('serial', 'overlap') if order == 'AB' else ('overlap', 'serial')
    location.mkdir(parents=True)
    write_new(location / 'plan.json', {'label': label, 'stage': stage, 'order': list(variants),
              'cpus': sorted(CPUS), 'production_workers': 2, 'audit_workers': 2,
              'driver': file_info(Path(__file__)), 'environment': environment(),
              'minimum_trial_free_bytes': TRIAL_MIN_FREE, 'running_free_reserve_bytes': RUN_FREE_RESERVE,
              'scope': 'A single sequential controlled local screening pair. No hosted-CI speedup is inferred.'})
    rows = {}
    for position, variant in enumerate(variants, 1):
        trial = location / (str(position) + '-' + variant)
        controller = launch_worker('_trial-worker', label=f'{label}-{position}-{variant}',
                                   extra=('--label', label, '--position', str(position), '--variant', variant,
                                          '--stage', stage), minimum_free=TRIAL_MIN_FREE,
                                   phase_path=trial / 'measure.phase')
        result = json.loads((trial / 'result.json').read_text())
        rows[variant] = {key: result[key] for key in ('call_wall_seconds', 'total_cpu_seconds',
                                                     'average_cpu_cores_used', 'complete_evidence_sha256')}
        rows[variant]['controller'] = controller
        rows[variant]['result_file'] = file_info(trial / 'result.json')
    require(rows['serial']['complete_evidence_sha256'] == rows['overlap']['complete_evidence_sha256'],
            'pair complete deterministic proofs differ')
    comparison = {'label': label, 'stage': stage, 'order': list(variants), 'runs': rows,
                  'saved_seconds': rows['serial']['call_wall_seconds'] - rows['overlap']['call_wall_seconds'],
                  'improvement_percent': 100 * (1 - rows['overlap']['call_wall_seconds'] / rows['serial']['call_wall_seconds']),
                  'scope': 'One same-host four-logical-CPU local recovery-chain screening pair; not a hosted full-CI claim.'}
    write_new(location / 'comparison.json', comparison)
    print(json.dumps(comparison, indent=2))


def main():
    # The controller blocks cancellation only until a spawned worker is owned.
    # The new process must not retain that inherited mask during its work.
    signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGINT, signal.SIGTERM})
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('prepare', '_prepare-worker', 'pair', '_trial-worker'))
    parser.add_argument('--label')
    parser.add_argument('--order', choices=('AB', 'BA'), default='AB')
    parser.add_argument('--stage', choices=('json-recovery', 'db-cache'), default='json-recovery')
    parser.add_argument('--position', type=int)
    parser.add_argument('--variant', choices=('serial', 'overlap'))
    args = parser.parse_args()
    if args.command == '_prepare-worker':
        prepare_worker()
    elif args.command == 'prepare':
        result = launch_worker('_prepare-worker', label='seed-preparation', minimum_free=SEED_MIN_FREE)
        print(json.dumps(result, indent=2))
    elif args.command == 'pair':
        require(args.label is not None, '--label is required')
        pair_controller(args.label, args.order, args.stage)
    else:
        require(args.label is not None and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}', args.label)
                and args.position in (1, 2) and args.variant is not None, 'invalid worker identity')
        trial_worker(args.label, args.position, args.variant, args.stage)


if __name__ == '__main__':
    main()
