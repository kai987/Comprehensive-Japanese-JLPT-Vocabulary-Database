#!/usr/bin/env python3
"""Observe existing GC behavior during one audit per fresh subprocess.

This is a diagnosis of the rejected initial optimization, not a new acceptance
benchmark. It never enables/disables GC, changes its thresholds, calls collect,
or runs a memory sampler. An archived module gets the original editorial path;
its profile initializer is wrapped once to retain only a weak reference for GC
phase attribution. Matching and validation functions are left untouched.
"""

import argparse
from datetime import datetime, timezone
import gc
import hashlib
import importlib.util
import inspect
import json
import os
from pathlib import Path
import platform
import resource
import subprocess
import sys
import time
import traceback
import weakref


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def file_proof(path):
    data = Path(path).read_bytes()
    return {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    indent=2, allow_nan=False) + '\n', encoding='utf-8')


def now():
    return datetime.now(timezone.utc).isoformat()


def child(args):
    repo, module_path = Path(args.repo).resolve(), Path(args.module).resolve()
    catalog, sources = Path(args.catalog).resolve(), Path(args.sources).resolve()
    sys.path[:0] = [str(repo), str(repo / 'benchmarks')]
    spec = importlib.util.spec_from_file_location('isolated_gc_audit_' + args.variant, module_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    # An archived module's __file__ is outside its original repository. Supply
    # exactly the registry used by the original run, without altering its bytes.
    module.EDITORIAL = repo / 'scripts/japanese-supplements.json'
    manifest = read_json(catalog / 'manifest.json')
    files = read_json(catalog / 'catalog-integrity.json')['files']
    profile = {}
    accepts_profile = 'profile' in inspect.signature(module.audit).parameters
    profile_ref = None
    if accepts_profile and hasattr(module, '_Profile'):
        original_profile_init = module._Profile.__init__

        def observe_profile_init(instance, output):
            nonlocal profile_ref
            original_profile_init(instance, output)
            # Weak reference only: retaining an audit frame or f_locals snapshot
            # would itself change the lifetime of core reconstruction objects.
            profile_ref = weakref.ref(instance)

        module._Profile.__init__ = observe_profile_init
    generations = {str(generation): {'starts': 0, 'stops': 0, 'wall_seconds': 0.0,
                                     'max_collection_seconds': 0.0,
                                     'collected': 0, 'uncollectable': 0}
                   for generation in range(3)}
    active = {}
    callback_errors = []
    by_phase = {}

    def current_audit_phase():
        if not accepts_profile:
            return 'unprofiled_audit'
        measurement = profile_ref() if profile_ref is not None else None
        return measurement.current if measurement is not None else 'audit_return_or_other'

    def observed_collection(phase, info):
        stamp = time.perf_counter()
        generation = info['generation']
        counters = generations[str(generation)]
        if phase == 'start':
            if generation in active:
                callback_errors.append('nested collection start for generation ' + str(generation))
            active[generation] = (stamp, current_audit_phase())
            counters['starts'] += 1
        elif phase == 'stop':
            counters['stops'] += 1
            record = active.pop(generation, None)
            if record is None:
                callback_errors.append('collection stop without start for generation ' + str(generation))
            else:
                began, label = record
                elapsed = stamp - began
                counters['wall_seconds'] += elapsed
                counters['max_collection_seconds'] = max(counters['max_collection_seconds'], elapsed)
                phase_counters = by_phase.setdefault(label, {
                    'collections': 0, 'wall_seconds': 0.0,
                    'generation_counts': dict.fromkeys(('0', '1', '2'), 0),
                    'generation_seconds': dict.fromkeys(('0', '1', '2'), 0.0)})
                phase_counters['collections'] += 1
                phase_counters['wall_seconds'] += elapsed
                phase_counters['generation_counts'][str(generation)] += 1
                phase_counters['generation_seconds'][str(generation)] += elapsed
            counters['collected'] += info.get('collected', 0)
            counters['uncollectable'] += info.get('uncollectable', 0)

    configuration_before = {'enabled': gc.isenabled(), 'threshold': gc.get_threshold(),
                            'count': gc.get_count(), 'stats': gc.get_stats(),
                            'preexisting_callback_count': len(gc.callbacks)}
    self_before = resource.getrusage(resource.RUSAGE_SELF)
    started_utc = now()
    started = time.perf_counter()
    error, proof = None, None
    gc.callbacks.append(observed_collection)
    try:
        proof = module.audit(catalog, manifest, files, sources,
                             **({'profile': profile} if accepts_profile else {}))
    except BaseException as caught:
        error = {'type': type(caught).__name__, 'message': str(caught),
                 'traceback': traceback.format_exc()}
    finally:
        elapsed = time.perf_counter() - started
        gc.callbacks.remove(observed_collection)
    self_after = resource.getrusage(resource.RUSAGE_SELF)
    configuration_after = {'enabled': gc.isenabled(), 'threshold': gc.get_threshold(),
                           'count': gc.get_count(), 'stats': gc.get_stats(),
                           'preexisting_callback_count': len(gc.callbacks)}
    unchanged = (configuration_before['enabled'] == configuration_after['enabled']
                 and configuration_before['threshold'] == configuration_after['threshold']
                 and configuration_before['preexisting_callback_count'] ==
                 configuration_after['preexisting_callback_count'])
    result = {'schema': 1, 'kind': 'observe-existing-gc-during-audit',
              'status': 'PASS' if error is None and not callback_errors and not active and unchanged else 'FAIL',
              'variant': args.variant, 'started_at_utc': started_utc, 'finished_at_utc': now(),
              'repo': str(repo), 'audit_module': {'path': str(module_path), **file_proof(module_path)},
              'editorial_registry': {'path': str(module.EDITORIAL), **file_proof(module.EDITORIAL)},
              'manifest': file_proof(catalog / 'manifest.json'),
              'catalog_inventory': file_proof(catalog / 'catalog-integrity.json'),
              'python': sys.version, 'platform': platform.platform(),
              'audit_wall_seconds': elapsed,
              'audit_user_cpu_seconds': self_after.ru_utime - self_before.ru_utime,
              'audit_system_cpu_seconds': self_after.ru_stime - self_before.ru_stime,
              'process_max_rss_kib': self_after.ru_maxrss if sys.platform != 'darwin' else self_after.ru_maxrss / 1024,
              'gc_configuration_before': configuration_before,
              'gc_configuration_after': configuration_after,
              'gc_configuration_unchanged': unchanged,
              'gc_by_generation': generations,
              'gc_by_profile_phase': by_phase,
              'gc_observed_wall_seconds': sum(row['wall_seconds'] for row in generations.values()),
              'gc_callback_errors': callback_errors, 'gc_active_after_audit': active,
              'audit_profile_enabled': accepts_profile, 'audit_profile': profile,
              'proof': proof, 'proof_canonical_sha256': digest(proof) if proof is not None else None,
              'error': error,
              'measurement_scope': 'GC callback intervals are already included in audit wall and profile phases. They are not additional time. No GC settings or thresholds changed; no explicit collection or RSS polling. Profile initialization is wrapped once to obtain only a weak reference; GC starts read its current label without retaining frames, payloads or the profile object. The small start-callback cost is included in observed GC duration.'}
    write_json(args.result, result)
    print(json.dumps({key: result[key] for key in ('status', 'variant', 'audit_wall_seconds',
                                                  'audit_user_cpu_seconds', 'audit_system_cpu_seconds',
                                                  'gc_observed_wall_seconds', 'gc_by_generation',
                                                  'proof_canonical_sha256')}, separators=(',', ':')), flush=True)
    if result['status'] != 'PASS':
        raise SystemExit(1)


def controller(args):
    output = Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    baseline, candidate = Path(args.baseline).resolve(), Path(args.candidate).resolve()
    modules = {'baseline': baseline / 'benchmarks/japanese_catalog_audit.py',
               'initial': Path(args.initial_module).resolve()}
    identities = {name: file_proof(path) for name, path in modules.items()}
    report = {'schema': 1, 'kind': 'rejected-initial-audit-gc-diagnosis',
              'status': 'running', 'started_at_utc': now(), 'driver': file_proof(__file__),
              'module_identities_before': identities, 'results': [],
              'scope': 'One fresh process per selected variant, with default GC unchanged. Diagnostic follow-up only, not multi-trial performance acceptance.'}
    write_json(output / 'comparison.json', report)
    try:
        for variant in args.variants:
            repo = baseline if variant == 'baseline' else candidate
            result_path = output / (variant + '.json')
            command = [sys.executable, str(Path(__file__).resolve()), '--child',
                       '--repo', str(repo), '--module', str(modules[variant]),
                       '--variant', variant, '--catalog', str(args.catalog),
                       '--sources', str(args.sources), '--result', str(result_path)]
            with (output / (variant + '.stdout.log')).open('w') as stdout, (output / (variant + '.stderr.log')).open('w') as stderr:
                subprocess.run(command, check=True, stdout=stdout, stderr=stderr, timeout=900,
                               env={**os.environ, 'PYTHONHASHSEED': '0', 'PYTHONDONTWRITEBYTECODE': '1'})
            result = read_json(result_path)
            if result['status'] != 'PASS':
                raise ValueError('diagnostic audit failed: ' + variant)
            if identities[variant] != {key: result['audit_module'][key] for key in ('bytes', 'sha256')}:
                raise ValueError('audit module changed during diagnosis: ' + variant)
            report['results'].append(result)
            write_json(output / 'comparison.json', report)
            print(json.dumps({'variant': variant, 'wall_seconds': result['audit_wall_seconds'],
                              'gc_seconds': result['gc_observed_wall_seconds'],
                              'gc_by_generation': result['gc_by_generation'],
                              'proof_sha256': result['proof_canonical_sha256']}, separators=(',', ':')), flush=True)
        report['module_identities_after'] = {name: file_proof(path) for name, path in modules.items()}
        if identities != report['module_identities_after']:
            raise ValueError('audit implementation changed during diagnosis')
        if len(report['results']) == 2:
            left, right = report['results']
            if canonical(left['proof']) != canonical(right['proof']):
                raise ValueError('complete audit proof differs between diagnostic runs')
            report['comparison'] = {
                'complete_proofs_equal': True,
                'wall_initial_minus_baseline_seconds': right['audit_wall_seconds'] - left['audit_wall_seconds'],
                'gc_initial_minus_baseline_seconds': right['gc_observed_wall_seconds'] - left['gc_observed_wall_seconds'],
                'cpu_initial_minus_baseline_seconds': (right['audit_user_cpu_seconds'] + right['audit_system_cpu_seconds']) -
                                                     (left['audit_user_cpu_seconds'] + left['audit_system_cpu_seconds'])}
        report['status'] = 'PASS'
    except BaseException as error:
        report.update(status='FAIL', error_type=type(error).__name__, error=str(error))
        raise
    finally:
        report['finished_at_utc'] = now()
        write_json(output / 'comparison.json', report)
    print(json.dumps({'status': report['status'], 'comparison': report.get('comparison')}, separators=(',', ':')), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--child', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--repo', help=argparse.SUPPRESS)
    parser.add_argument('--module', help=argparse.SUPPRESS)
    parser.add_argument('--variant', help=argparse.SUPPRESS)
    parser.add_argument('--result', help=argparse.SUPPRESS)
    parser.add_argument('--baseline')
    parser.add_argument('--candidate')
    parser.add_argument('--initial-module')
    parser.add_argument('--catalog', required=True)
    parser.add_argument('--sources', required=True)
    parser.add_argument('--output')
    parser.add_argument('--variants', nargs='+', choices=('baseline', 'initial'), default=['baseline', 'initial'])
    args = parser.parse_args()
    if args.child:
        if not all((args.repo, args.module, args.variant, args.result)):
            parser.error('child parameters missing')
        child(args)
    else:
        if not all((args.baseline, args.candidate, args.initial_module, args.output)):
            parser.error('baseline, candidate, initial-module and output are required')
        if args.variants not in (['baseline'], ['initial'], ['baseline', 'initial']):
            parser.error('diagnostic order must be baseline then initial, or one selected variant')
        controller(args)


if __name__ == '__main__':
    main()
