#!/usr/bin/env python3
"""Controlled, read-only Japanese audit comparison in fresh subprocesses.

This driver lives outside the repository under test. It never builds a catalog,
changes an input, or disables verification. All timings concern repeated audits
of the same previously sealed catalog with warm filesystem cache. They are not
whole-CI timings or an estimate of cold storage latency.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import importlib
import inspect
import json
import math
import os
from pathlib import Path
import platform
import resource
import signal
import statistics
import subprocess
import sys
import time
import traceback


SCHEMA = 1
INVENTORY = 'catalog-integrity.json'
PROFILE_PHASES = {
    'input_file_proof', 'structural_validation', 'source_loading', 'source_index',
    'editorial_loading', 'sidecar_reads', 'core_reads', 'core_reconstruction',
    'provenance', 'orchestration',
}
PROFILE_COUNTERS = {
    'core_entries', 'core_senses', 'source_records', 'core_files_read',
    'japanese_buckets', 'source_pos_computations', 'source_english_computations',
    'target_projection_computations', 'target_english_computations',
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def sha(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write_json(path, value):
    path = Path(path)
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True,
                               indent=2, allow_nan=False) + '\n', encoding='utf-8')


def file_proof(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink(), f'not a regular input: {path}')
    h, size = hashlib.sha256(), 0
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            size += len(block)
            h.update(block)
    return {'bytes': size, 'sha256': h.hexdigest()}


def git(repo, *args):
    return subprocess.check_output(['git', '-C', str(repo), *args], text=True).strip()


def implementation_snapshot(repo):
    # Include all tracked production/audit inputs, plus untracked Python files.
    # No cached Python bytecode is considered an implementation input.
    tracked = git(repo, 'ls-files', '--', 'scripts', 'benchmarks').splitlines()
    selected = {relative for relative in tracked if (repo / relative).is_file()}
    for folder in ('scripts', 'benchmarks'):
        selected.update(path.relative_to(repo).as_posix()
                        for path in (repo / folder).rglob('*.py'))
    files = {relative: file_proof(repo / relative) for relative in sorted(selected)}
    return {'head_sha': git(repo, 'rev-parse', 'HEAD'),
            'status_porcelain': git(repo, 'status', '--porcelain=v1'),
            'files': files, 'files_sha256': sha(files)}


def input_snapshot(catalog, sources, baseline, candidate):
    manifest_raw = file_proof(catalog / 'manifest.json')
    inventory_raw = file_proof(catalog / INVENTORY)
    manifest, inventory = read_json(catalog / 'manifest.json'), read_json(catalog / INVENTORY)
    expected = inventory['files']
    require(isinstance(expected, dict) and expected, 'missing catalog file inventory')
    require(canonical(expected.get('manifest.json')) == canonical(manifest_raw),
            'manifest bytes differ from sealed inventory')
    disk = {}
    for path in sorted(catalog.rglob('*')):
        require(not path.is_symlink(), f'symlink in catalog: {path}')
        if path.is_dir():
            continue
        require(path.is_file(), f'unexpected catalog filesystem object: {path}')
        relative = path.relative_to(catalog).as_posix()
        if relative != INVENTORY:
            disk[relative] = file_proof(path)
    require(canonical(disk) == canonical(expected), 'catalog does not match full sealed inventory')
    lock_path = Path('scripts/japanese-source-lock.json')
    require(file_proof(baseline / lock_path) == file_proof(candidate / lock_path),
            'baseline and candidate Japanese source locks differ')
    lock = read_json(baseline / lock_path)
    source_files = {}
    for entry in lock['files']:
        relative = entry['filename']
        require(Path(relative).name == relative and relative not in source_files,
                'unsafe or duplicate source filename')
        actual = file_proof(sources / relative)
        require(canonical(actual) == canonical({key: entry[key] for key in ('bytes', 'sha256')}),
                'source archive differs from pinned lock: ' + relative)
        source_files[relative] = actual
    return {'catalog_path': str(catalog), 'source_path': str(sources),
            'manifest': manifest_raw, 'inventory': inventory_raw,
            'catalog_files_sha256': sha(disk), 'catalog_file_count': len(disk) + 1,
            'catalog_bytes_including_inventory': sum(row['bytes'] for row in disk.values()) + inventory_raw['bytes'],
            'catalog_version': manifest['version'], 'catalog_entries': manifest['entries'],
            'producer': inventory.get('producer'), 'source_files': source_files,
            'source_files_sha256': sha(source_files)}


def environment():
    cpuinfo = Path('/proc/cpuinfo').read_text() if Path('/proc/cpuinfo').exists() else ''
    models = sorted({line.split(':', 1)[1].strip() for line in cpuinfo.splitlines()
                     if line.startswith('model name')})
    values = {'python': sys.version, 'python_executable': sys.executable,
              'platform': platform.platform(), 'machine': platform.machine(),
              'logical_cpu_count': os.cpu_count(), 'cpu_models': models,
              'affinity': sorted(os.sched_getaffinity(0)) if hasattr(os, 'sched_getaffinity') else None}
    for name, path in [('load_average', '/proc/loadavg'),
                       ('cgroup_cpu_max', '/sys/fs/cgroup/cpu.max'),
                       ('cgroup_memory_max', '/sys/fs/cgroup/memory.max')]:
        if Path(path).is_file():
            values[name] = Path(path).read_text().strip()
    return values


def usage_delta(before, after):
    return {'user_seconds': after.ru_utime - before.ru_utime,
            'system_seconds': after.ru_stime - before.ru_stime,
            'max_rss_kib': after.ru_maxrss if sys.platform != 'darwin' else after.ru_maxrss / 1024,
            'minor_faults': after.ru_minflt - before.ru_minflt,
            'major_faults': after.ru_majflt - before.ru_majflt,
            'voluntary_context_switches': after.ru_nvcsw - before.ru_nvcsw,
            'involuntary_context_switches': after.ru_nivcsw - before.ru_nivcsw}


def child(args):
    repo = Path(args.repo).resolve()
    sys.path[:0] = [str(repo), str(repo / 'benchmarks')]
    catalog, sources = Path(args.catalog).resolve(), Path(args.sources).resolve()
    manifest = read_json(catalog / 'manifest.json')
    files = read_json(catalog / INVENTORY)['files']
    profile, profiles = {}, {}
    if args.mode == 'japanese':
        function = importlib.import_module('japanese_catalog_audit').audit
        accepts_profile = 'profile' in inspect.signature(function).parameters
    else:
        function = importlib.import_module('build_audit_workers').optional_layer_audits
        accepts_profile = 'profiles' in inspect.signature(function).parameters
    if args.variant == 'candidate':
        require(accepts_profile, 'candidate does not expose requested diagnostic profile API')
    self_before = resource.getrusage(resource.RUSAGE_SELF)
    children_before = resource.getrusage(resource.RUSAGE_CHILDREN)
    started_utc = now()
    started = time.perf_counter()
    if args.mode == 'japanese':
        proof = function(catalog, manifest, files, sources,
                         **({'profile': profile} if accepts_profile else {}))
        audit_seconds, groups = {}, {}
        profiles = {'japanese_catalog': profile} if accepts_profile else {}
    else:
        proof, audit_seconds, groups = function(
            catalog, repo, manifest, files, sources, workers=2,
            **({'profiles': profiles} if accepts_profile else {}))
    wall = time.perf_counter() - started
    self_after = resource.getrusage(resource.RUSAGE_SELF)
    children_after = resource.getrusage(resource.RUSAGE_CHILDREN)
    result = {'schema': SCHEMA, 'mode': args.mode, 'variant': args.variant,
              'repo': str(repo), 'started_at_utc': started_utc, 'finished_at_utc': now(),
              'audit_call_wall_seconds': wall, 'proof': proof,
              'proof_canonical_sha256': sha(proof),
              'profile_enabled': accepts_profile, 'profiles': profiles,
              'optional_audit_seconds': audit_seconds, 'audit_groups': groups,
              'rusage_self': usage_delta(self_before, self_after),
              'rusage_children': usage_delta(children_before, children_after)}
    result['process_tree_cpu_seconds'] = sum(result[key][part] for key in ('rusage_self', 'rusage_children')
                                             for part in ('user_seconds', 'system_seconds'))
    write_json(args.result, result)
    print(json.dumps({'mode': args.mode, 'variant': args.variant,
                      'audit_call_wall_seconds': wall, 'proof_canonical_sha256': sha(proof)},
                     separators=(',', ':')), flush=True)


def sampled_group_rss(pgid):
    """Sum live RSS in this fresh process group; shared pages count per process."""
    if sys.platform != 'linux':
        return None, None
    rss, processes = 0, 0
    pagesize = os.sysconf('SC_PAGE_SIZE')
    for path in Path('/proc').iterdir():
        if not path.name.isdigit():
            continue
        try:
            raw = (path / 'stat').read_text()
            fields = raw[raw.rfind(')') + 2:].split()
            if int(fields[2]) == pgid:
                rss += int(fields[21]) * pagesize
                processes += 1
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
    return rss, processes


def validate_profiles(result):
    if result['variant'] != 'candidate':
        return
    require(result['profile_enabled'], 'candidate profiling was not enabled')
    profile = result['profiles'].get('japanese_catalog')
    require(isinstance(profile, dict)
            and set(profile) == {'schema', 'phases_seconds', 'counters', 'total_seconds'},
            'missing candidate Japanese audit profile')
    phases = profile.get('phases_seconds')
    require(type(profile.get('schema')) is int and profile['schema'] == 1
            and isinstance(phases, dict) and set(phases) == PROFILE_PHASES,
            'candidate profile schema or phase map is missing')
    require(all(type(value) in (int, float) and math.isfinite(value) and value >= 0
                for value in phases.values()), 'invalid phase duration')
    total = profile.get('total_seconds')
    require(type(total) in (int, float) and math.isfinite(total) and total >= 0,
            'invalid profile total duration')
    worker = (result['audit_call_wall_seconds'] if result['mode'] == 'japanese'
              else result['optional_audit_seconds']['japanese_catalog'])
    require(type(worker) in (int, float) and math.isfinite(worker) and worker >= 0
            and total <= worker + 0.005, 'profile exceeds its enclosing audit interval')
    # v1 phases partition the profiled interval through proof/counter assembly.
    # The external call also includes final diagnostic emission and teardown.
    require(math.isclose(sum(phases.values()), total, rel_tol=1e-10, abs_tol=1e-8),
            'diagnostic phases do not partition the profiled audit interval')
    outer = (result['audit_call_wall_seconds'] if result['mode'] == 'japanese'
             else result['optional_audit_seconds']['japanese_catalog'])
    require(total <= outer + 0.005, 'profile exceeds its enclosing audit interval')
    counters = profile.get('counters')
    require(isinstance(counters, dict) and set(counters) == PROFILE_COUNTERS,
            'candidate counters are missing')
    require(all(type(value) is int and value >= 0 for value in counters.values()),
            'invalid diagnostic work counter')
    proof = result['proof'] if result['mode'] == 'japanese' else result['proof']['japanese_verification']
    require(counters['core_entries'] == proof['core_entries_checked'] and
            counters['source_records'] == proof['source_records_checked'],
            'diagnostic coverage differs from independent proof')
    require(counters['core_files_read'] == 1024 and counters['japanese_buckets'] == 256,
            'expected full real-catalog shard coverage is missing')
    require(counters['target_projection_computations'] <= counters['core_senses'] and
            counters['target_english_computations'] <= counters['core_senses'] and
            counters['source_english_computations'] <= counters['source_pos_computations'] <= counters['source_records'],
            'derived data were computed more than once within an audit')


def run_sample(args, output, repo, variant, mode, pair_number, sample_number):
    name = f'{sample_number:02d}-{mode}-pair{pair_number}-{variant}'
    result_path = output / (name + '.json')
    command = [sys.executable, str(Path(__file__).resolve()), '--child', '--repo', str(repo),
               '--catalog', str(args.catalog), '--sources', str(args.sources),
               '--variant', variant, '--mode', mode, '--result', str(result_path)]
    started, started_utc = time.perf_counter(), now()
    peak_rss, max_processes, samples = 0, 0, 0
    with (output / (name + '.stdout.log')).open('w') as stdout, (output / (name + '.stderr.log')).open('w') as stderr:
        process = subprocess.Popen(command, stdout=stdout, stderr=stderr, start_new_session=True,
                                   env={**os.environ, 'PYTHONHASHSEED': '0', 'PYTHONDONTWRITEBYTECODE': '1'})
        try:
            while True:
                current_rss, count = sampled_group_rss(process.pid)
                if current_rss is not None:
                    peak_rss = max(peak_rss, current_rss)
                    max_processes = max(max_processes, count)
                    samples += 1
                if process.poll() is not None:
                    break
                if time.perf_counter() - started > args.timeout_seconds:
                    raise TimeoutError(f'{name} exceeded {args.timeout_seconds} seconds')
                time.sleep(args.sample_interval_seconds)
            require(process.returncode == 0, f'{name} failed with exit code {process.returncode}; see stderr log')
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
    controller_wall = time.perf_counter() - started
    result = read_json(result_path)
    require(sha(result['proof']) == result['proof_canonical_sha256'], 'child proof digest mismatch')
    validate_profiles(result)
    result.update(sample_name=name, pair_number=pair_number, sample_number=sample_number,
                  subprocess_wall_seconds=controller_wall, controller_started_at_utc=started_utc,
                  process_group_sampled_peak_rss_bytes=peak_rss if samples else None,
                  process_group_max_live_processes=max_processes if samples else None,
                  process_group_rss_sample_count=samples,
                  process_group_rss_sample_interval_seconds=args.sample_interval_seconds)
    proof_path = output / (name + '.proof.json')
    proof_path.write_bytes(canonical(result['proof']) + b'\n')
    result['proof_file'] = {'path': proof_path.name, **file_proof(proof_path)}
    write_json(result_path, result)
    print(json.dumps({'sample': name, 'wall_seconds': round(result['audit_call_wall_seconds'], 6),
                      'sampled_group_peak_rss_mib': round(peak_rss / 1024 ** 2, 3) if samples else None,
                      'proof_sha256': result['proof_canonical_sha256']}, separators=(',', ':')), flush=True)
    return result


def statistic(values):
    return {'count': len(values), 'min': min(values), 'median': statistics.median(values),
            'max': max(values), 'values': values}


def summarize(results, modes):
    summary = {}
    for mode in modes:
        subset = [result for result in results if result['mode'] == mode]
        variants = {}
        for variant in ('baseline', 'candidate'):
            rows = [result for result in subset if result['variant'] == variant]
            variants[variant] = {
                'audit_call_wall_seconds': statistic([row['audit_call_wall_seconds'] for row in rows]),
                'subprocess_wall_seconds': statistic([row['subprocess_wall_seconds'] for row in rows]),
                'process_tree_cpu_seconds': statistic([row['process_tree_cpu_seconds'] for row in rows]),
                'sampled_group_peak_rss_bytes': statistic([row['process_group_sampled_peak_rss_bytes'] for row in rows])
                if all(row['process_group_sampled_peak_rss_bytes'] is not None for row in rows) else None,
                'proof_canonical_sha256': rows[0]['proof_canonical_sha256'],
            }
        baseline = variants['baseline']['audit_call_wall_seconds']['median']
        candidate = variants['candidate']['audit_call_wall_seconds']['median']
        pairs = []
        for number in sorted({row['pair_number'] for row in subset}):
            pair = [row for row in subset if row['pair_number'] == number]
            old = next(row for row in pair if row['variant'] == 'baseline')
            new = next(row for row in pair if row['variant'] == 'candidate')
            pairs.append({'pair': number, 'order': [row['variant'] for row in pair],
                          'baseline_seconds': old['audit_call_wall_seconds'],
                          'candidate_seconds': new['audit_call_wall_seconds'],
                          'saved_seconds': old['audit_call_wall_seconds'] - new['audit_call_wall_seconds'],
                          'reduction_percent': 100 * (old['audit_call_wall_seconds'] - new['audit_call_wall_seconds']) /
                                               old['audit_call_wall_seconds']})
        summary[mode] = {'variants': variants, 'pairs': pairs,
                         'median_saved_seconds': baseline - candidate,
                         'median_reduction_percent': 100 * (baseline - candidate) / baseline,
                         'all_canonical_proofs_equal': len({row['proof_canonical_sha256'] for row in subset}) == 1}
    return summary


def controller(args):
    require(args.pairs >= 3, 'at least three paired trials are required')
    require(args.sample_interval_seconds >= 0.01, 'RSS sampling interval is too aggressive')
    output = Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    args.catalog, args.sources = Path(args.catalog).resolve(), Path(args.sources).resolve()
    baseline, candidate = Path(args.baseline).resolve(), Path(args.candidate).resolve()
    report = {'schema': SCHEMA, 'started_at_utc': now(), 'status': 'running',
              'environment_before': environment(), 'driver': file_proof(__file__),
              'modes': args.modes, 'pairs_per_mode': args.pairs,
              'method': {
                  'fresh_python_process_per_sample': True, 'candidate_profile_enabled': True,
                  'baseline_profile_enabled_if_available': True, 'hash_seed': '0',
                  'pair_order': 'B,C / C,B / B,C alternating within each mode',
                  'filesystem_cache': 'full input checksum preflight before trials; no cache drops; repeated audit of same files',
                  'timed_region': 'audit function call after imports and manifest/inventory parsing; excludes proof serialization',
                  'subprocess_wall': 'controller wall includes interpreter startup, imports, JSON read/write and RSS polling',
                  'rusage_max_rss': 'self is process high-water mark; children is largest terminated child high-water mark, not a sum',
                  'sampled_group_rss': 'sum of simultaneous /proc RSS for fresh subprocess process group; shared pages counted per process; sampled peak is a lower bound, not PSS',
                  'claim_boundary': 'local fixed-catalog audit experiment; no direct whole-CI speedup claim'},
              'results': []}
    try:
        report['implementations_before'] = {'baseline': implementation_snapshot(baseline),
                                           'candidate': implementation_snapshot(candidate)}
        old_scripts = {key: value for key, value in report['implementations_before']['baseline']['files'].items()
                       if key.startswith('scripts/')}
        new_scripts = {key: value for key, value in report['implementations_before']['candidate']['files'].items()
                       if key.startswith('scripts/')}
        require(canonical(old_scripts) == canonical(new_scripts), 'this benchmark requires unchanged production scripts')
        report['production_inputs_unchanged'] = True
        report['inputs_before'] = input_snapshot(args.catalog, args.sources, baseline, candidate)
        write_json(output / 'comparison.json', report)
        sample_number = 0
        for mode in args.modes:
            expected_proof = None
            for pair_number in range(1, args.pairs + 1):
                order = ('baseline', 'candidate') if pair_number % 2 else ('candidate', 'baseline')
                for variant in order:
                    sample_number += 1
                    repo = baseline if variant == 'baseline' else candidate
                    require(implementation_snapshot(repo)['files_sha256'] ==
                            report['implementations_before'][variant]['files_sha256'],
                            'implementation files changed during benchmark: ' + variant)
                    result = run_sample(args, output, repo, variant, mode, pair_number, sample_number)
                    current = canonical(result['proof'])
                    if expected_proof is None:
                        expected_proof = current
                    require(current == expected_proof, 'complete audit proof differs in ' + result['sample_name'])
                    report['results'].append(result)
                    write_json(output / 'comparison.json', report)
        report['inputs_after'] = input_snapshot(args.catalog, args.sources, baseline, candidate)
        require(canonical(report['inputs_before']) == canonical(report['inputs_after']),
                'catalog or source bytes changed during benchmark')
        report['implementations_after'] = {'baseline': implementation_snapshot(baseline),
                                          'candidate': implementation_snapshot(candidate)}
        for variant in ('baseline', 'candidate'):
            require(report['implementations_before'][variant]['files_sha256'] ==
                    report['implementations_after'][variant]['files_sha256'],
                    'implementation files changed during benchmark: ' + variant)
        report['summary'] = summarize(report['results'], args.modes)
        report['status'] = 'PASS'
    except BaseException as error:
        report.update(status='FAIL', error_type=type(error).__name__, error=str(error), traceback=traceback.format_exc())
        raise
    finally:
        report['finished_at_utc'] = now()
        report['environment_after'] = environment()
        write_json(output / 'comparison.json', report)
    print(json.dumps({'status': report['status'], 'summary': report['summary']}, separators=(',', ':')), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--child', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--repo', help=argparse.SUPPRESS)
    parser.add_argument('--result', help=argparse.SUPPRESS)
    parser.add_argument('--variant', choices=('baseline', 'candidate'), help=argparse.SUPPRESS)
    parser.add_argument('--mode', choices=('japanese', 'optional'), help=argparse.SUPPRESS)
    parser.add_argument('--baseline')
    parser.add_argument('--candidate')
    parser.add_argument('--catalog', required=True)
    parser.add_argument('--sources', required=True)
    parser.add_argument('--output')
    parser.add_argument('--modes', nargs='+', choices=('japanese', 'optional'), default=['japanese', 'optional'])
    parser.add_argument('--pairs', type=int, default=3)
    parser.add_argument('--timeout-seconds', type=float, default=900)
    parser.add_argument('--sample-interval-seconds', type=float, default=0.05)
    args = parser.parse_args()
    if args.child:
        require(all((args.repo, args.result, args.variant, args.mode)), 'child parameters missing')
        child(args)
    else:
        require(all((args.baseline, args.candidate, args.output)), 'baseline, candidate and output are required')
        require(len(args.modes) == len(set(args.modes)), 'modes must be unique')
        controller(args)


if __name__ == '__main__':
    main()
