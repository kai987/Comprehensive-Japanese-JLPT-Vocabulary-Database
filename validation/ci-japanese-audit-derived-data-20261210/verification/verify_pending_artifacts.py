#!/usr/bin/env python3
"""Independent, read-only early-pending-JSON CI artifact acceptance.

Only Python standard-library code is used. No candidate benchmark, snapshot
helper, producer, or audit module is imported or executed. The retained pure
proof/timing routines were copied from the separately implemented PR 70
artifact verifier. This adapts the accepted PR 73 checker for stage schema 3,
snapshot schema 2 and an early JSON seed with no cold-comparison authority.
All DAG, transport, snapshot, pending-authority and log checks are independent.
Japanese audit profile v1 is checked as a separate diagnostic record; it never
changes the original complete proof digests or grants content authority.

Exit 0: PASS within stated evidence boundaries; 1: FAIL; 2: INCOMPLETE.
Every invocation emits one JSON receipt. Required complete reports are never
substituted with earlier runs. --json-state-zip optionally verifies every byte
of the actual sealed JSON snapshot directly in its original downloaded ZIP.
"""

import argparse
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import re
import statistics
import stat
import subprocess
import sys
import zipfile


WORK = Path('/workspace/scratch/83b9237bce6f/ci-pending-work')
PRIOR_WORK = WORK.parent / 'ci-opt-work'
SCENARIOS = ('baseline', 'candidate', 'db-seed', 'db-warm', 'db-partial',
             'json-seed', 'json-warm', 'json-missing', 'json-corrupt')
STAGE_SCENARIOS = {
    'cold': SCENARIOS[:2], 'db-seed': ('db-seed',), 'seed': SCENARIOS[:3],
    'db-cache': SCENARIOS[3:5], 'json-seed': ('json-seed',),
    'json-warm': ('json-warm',), 'json-recovery': SCENARIOS[7:],
}
LAYERS = ('master', 'examples', 'chinese')
OPTIONAL_STAGES = ['japanese_catalog', 'japanese_learning', 'pitch_accent']
OPTIONAL_PROOFS = ('paging_verification', 'japanese_verification',
                   'japanese_learning_verification', 'pitch_accent_verification')
AUDIT_STAGES = {
    'source_verification', 'db_master_integrity_fingerprint',
    'db_examples_integrity_fingerprint', 'db_chinese_sidecar_integrity_fingerprint',
    'chinese_correction_inputs', 'chinese_sidecar_corrections',
    'chinese_reconstruction', 'chinese_references_and_candidates',
    'chinese_supplements', 'chinese_public_corrections',
    'chinese_candidate_normalization', 'paged_catalog',
    'japanese_catalog', 'japanese_learning', 'pitch_accent', 'catalog_cache_checks',
}
BASELINE_STAGES = AUDIT_STAGES - {
    'chinese_correction_inputs', 'chinese_sidecar_corrections',
    'chinese_supplements', 'chinese_public_corrections', *OPTIONAL_STAGES,
}
BENCHMARKS = (
    'data-build-performance.py', 'build_audit_workers.py',
    'chinese_correction_audit.py', 'chinese_matching_audit.py',
    'historical_context.py', 'paged_catalog_audit.py', 'japanese_catalog_audit.py',
    'japanese_learning_audit.py', 'pitch_accent_audit.py',
)
BASELINE = 'a2e4f96befb3c9918cda204f42cfcbfebc776d61'
TOMOSHI = '86d95f8f0760ce6cc8505c467c6b5613010a3ba8a0ea4c9e9427eb521f0e29bc'
SOURCES = {
    'JMdict_NG.gz': {'sha256': '18bcfffb78a3d3d00b2d54280aa9569bceb712dd251e4cf1b0214f03c392df66', 'bytes': 22745874},
    'JMdict_e_NG_examp.gz': {'sha256': '0c27a0f4e78d48dc5951664859caf95e7ed8ac51f764497b86305f94e0d89d20', 'bytes': 13782081},
}
PRIOR_DIGESTS = {
    'baseline': 'e8d16def9ffbbf36a1ddaf67341d6a702330b022199a10825e327125a7232a77',
    'candidate': 'dfca6e8ae40fb0e2c98f6d50a9981c08d0db94e54e89a7c6042242df91f35882',
}
PRIOR_REFERENCE_SHA256 = '9cc6ba34ccfc25cc2eab877ab628892b5508325d8d5709d00d76641083709813'
TIMING_KEYS = {'phase_seconds', 'audit_seconds', 'audit_groups',
               'audit_profiles', 'phases_seconds', 'total_seconds',
               'audit_wall_seconds', 'subprocess_wall_seconds',
               'cache_check_runs_seconds'}
JAPANESE_PROFILE_PHASES = {
    'input_file_proof', 'structural_validation', 'source_loading', 'source_index',
    'editorial_loading', 'sidecar_reads', 'core_reads', 'core_reconstruction',
    'provenance', 'orchestration',
}
JAPANESE_PROFILE_COUNTERS = {
    'core_entries', 'core_senses', 'source_records', 'core_files_read',
    'japanese_buckets', 'source_pos_computations', 'source_english_computations',
    'target_projection_computations', 'target_english_computations',
}
SHA = re.compile(r'[0-9a-f]{64}\Z')


class Invalid(Exception):
    pass


class Missing(Invalid):
    pass


class Checks:
    def __init__(self):
        self.count = 0
        self.sections = []
        self.failure_details = None

    def require(self, condition, description):
        self.count += 1
        if not condition:
            raise Invalid(description)

    def equal(self, actual, expected, description):
        same = canonical(actual) == canonical(expected)
        if not same:
            self.failure_details = {
                'check': description, 'actual_canonical_sha256': digest(actual),
                'expected_canonical_sha256': digest(expected),
                'differences': first_differences(actual, expected),
            }
            if isinstance(actual, dict) and isinstance(expected, dict):
                self.failure_details['different_top_level_keys'] = [
                    key for key in sorted(set(actual) | set(expected))
                    if key not in actual or key not in expected
                    or canonical(actual[key]) != canonical(expected[key])
                ]
                if 'public_manifest' in actual and 'public_manifest' in expected:
                    self.failure_details['manifest_differences'] = first_differences(
                        actual['public_manifest'], expected['public_manifest'])
        self.require(same, description)

    def section(self, name):
        self.sections.append(name)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def first_differences(actual, expected, limit=10):
    differences = []

    def visit(left, right, path):
        if len(differences) >= limit:
            return
        if type(left) is not type(right):
            differences.append({'path': path, 'actual_type': type(left).__name__, 'expected_type': type(right).__name__})
        elif isinstance(left, dict):
            if set(left) != set(right):
                differences.append({'path': path, 'extra_keys': sorted(set(left) - set(right))[:8],
                                    'missing_keys': sorted(set(right) - set(left))[:8]})
            for key in sorted(set(left) & set(right)):
                if len(differences) >= limit:
                    break
                visit(left[key], right[key], path + '/' + key.replace('~', '~0').replace('/', '~1'))
        elif isinstance(left, list):
            if len(left) != len(right):
                differences.append({'path': path, 'actual_length': len(left), 'expected_length': len(right)})
            for index, (lvalue, rvalue) in enumerate(zip(left, right)):
                if len(differences) >= limit:
                    break
                visit(lvalue, rvalue, path + '/' + str(index))
        elif left != right:
            differences.append({'path': path,
                                'actual': left[:300] if isinstance(left, str) else left,
                                'expected': right[:300] if isinstance(right, str) else right})

    visit(actual, expected, '')
    return differences


def file_info(path):
    path = Path(path)
    if not path.is_file() or path.is_symlink():
        raise Missing('Missing regular file: ' + str(path))
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return {'bytes': path.stat().st_size, 'sha256': h.hexdigest()}


def read_json(path):
    path = Path(path)
    if not path.is_file() or path.is_symlink():
        raise Missing('Missing regular JSON file: ' + str(path))
    if path.stat().st_size > 256 * 1024 * 1024:
        raise Invalid('JSON exceeds 256 MiB: ' + str(path))

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise Invalid('Duplicate JSON key in ' + str(path) + ': ' + key)
            result[key] = value
        return result

    def number(text):
        result = float(text)
        if not math.isfinite(result):
            raise Invalid('Non-finite JSON number in ' + str(path))
        return result

    def nonfinite(text):
        raise Invalid('Non-finite JSON constant in ' + str(path) + ': ' + text)

    return json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique,
                      parse_float=number, parse_constant=nonfinite)


def choose(root, name, supplied=None, kind=None):
    if supplied:
        return Path(supplied)
    choices = sorted(Path(root).rglob(name))
    if kind:
        choices = [p for p in choices if read_json(p).get('kind') == kind]
    if not choices:
        raise Missing('Required artifact absent: ' + name + (' / ' + kind if kind else ''))
    if len({file_info(p)['sha256'] for p in choices}) != 1:
        raise Invalid('Conflicting copies of ' + name + (' / ' + kind if kind else ''))
    return choices[0]


def safe_relative(name):
    return (isinstance(name, str) and bool(name) and name != '.'
            and len(name) <= 4096 and not any(ord(c) < 32 or ord(c) == 127 for c in name)
            and not PurePosixPath(name).is_absolute()
            and '..' not in PurePosixPath(name).parts
            and '\\' not in name and PurePosixPath(name).as_posix() == name)


def check_file_proof(checks, proof, label):
    checks.require(isinstance(proof, dict) and set(proof) == {'bytes', 'sha256'}, label + ': file proof shape')
    checks.require(type(proof['bytes']) is int and proof['bytes'] > 0, label + ': positive byte count')
    checks.require(isinstance(proof['sha256'], str) and SHA.fullmatch(proof['sha256']), label + ': SHA-256')


def check_no_times(checks, value, label):
    stack = [value]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            checks.require(not TIMING_KEYS.intersection(node), label + ': timings inside deterministic proof')
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)


def check_proof(checks, proof, expected, label):
    checks.equal(proof, expected, label + ': complete canonical proof differs from prior real execution')
    check_no_times(checks, proof, label)
    manifest, files = proof['public_manifest'], proof['public_files']
    checks.require(type(manifest['entries']) is int and manifest['entries'] == 219427, label + ': full source entry count')
    checks.require(manifest['snapshot'] == SOURCES['JMdict_NG.gz']['sha256']
                   and manifest['created'] == '2026-12-07', label + ': manifest source/date')
    for name, info in files.items():
        checks.require(safe_relative(name), label + ': invalid inventory path')
        check_file_proof(checks, info, label + '/' + name)
    checks.require(manifest['bytes'] == sum(p['bytes'] for p in files.values()), label + ': manifest total bytes')
    checks.require(set(proof['public_files_normalized']) == set(files), label + ': normalized inventory scope')
    for key in ('master', 'examples', 'chinese_sidecar', 'chinese_sidecar_normalized'):
        if key not in proof:
            continue
        fingerprint = proof[key]
        checks.require(set(fingerprint) == {'schema_sha256', 'tables'}
                       and SHA.fullmatch(fingerprint['schema_sha256']), label + ': DB fingerprint schema')
        for table, info in fingerprint['tables'].items():
            checks.require(set(info) == {'rows', 'sha256'} and type(info['rows']) is int
                           and info['rows'] >= 0 and SHA.fullmatch(info['sha256']), label + ': DB rows/hash ' + table)
    for key in OPTIONAL_PROOFS:
        if key not in proof:
            continue
        extension = proof[key]
        names = extension['files']
        checks.require(isinstance(names, list) and len(names) == len(set(names))
                       and len(names) == extension['file_count'] and all(n in files for n in names), label + ': optional file scope ' + key)
        subset = {name: files[name] for name in names}
        checks.require(extension['files_sha256'] == digest(subset), label + ': optional inventory digest ' + key)
        if 'bytes' in extension:
            checks.require(extension['bytes'] == sum(p['bytes'] for p in subset.values()), label + ': optional bytes ' + key)
    if 'japanese_verification' in proof:
        j = proof['japanese_verification']
        checks.require(j['raw_source_provenance_sha256'] == digest(j['raw_source_provenance']), label + ': Japanese source provenance digest')
        checks.require(j['core_entries_checked'] == manifest['entries'], label + ': Japanese complete core scope')
        for key, count in j['counts'].items():
            checks.require(manifest['japanese' + key.title() + 'Count'] == count, label + ': Japanese manifest counts')
        learning = proof['japanese_learning_verification']
        checks.require(learning['files'] == [manifest['version'] + '/japanese-learning.json'], label + ': exact learning file')
        checks.require(learning['file_sha256'] == files[learning['files'][0]]['sha256'], label + ': learning file SHA')
        for key in ('entry', 'note'):
            checks.require(manifest['japaneseLearning' + key.title() + 'Count'] == learning['counts'][key], label + ': learning manifest counts')
        pitch = proof['pitch_accent_verification']
        for key in ('entry', 'pattern', 'target'):
            checks.require(manifest['pitchAccent' + key.title() + 'Count'] == pitch['counts'][key], label + ': pitch manifest counts')
        dependencies = {name: info for name, info in files.items() if name.startswith(manifest['version'] + '/entries/')}
        checks.require(pitch['dependency_file_count'] == len(dependencies)
                       and pitch['dependency_files_sha256'] == digest(dependencies), label + ': pitch complete core dependency digest')
        checks.require(j['counts']['reviewed'] == 0 and learning['counts']['reviewed'] == 0
                       and pitch['humanSemanticReview'] is False, label + ': human review attribution')


def comparison_core(proof):
    """Independent core projection; all excluded proofs are checked separately."""
    result = dict(proof)
    for key in tuple(result):
        if key.endswith('_normalized'):
            result[key.removesuffix('_normalized')] = result.pop(key)
    manifest = dict(result['public_manifest'])
    version = manifest['version']
    optional_files = set()
    for key in OPTIONAL_PROOFS:
        optional_files.update(result.pop(key, {}).get('files', []))
    result['public_files'] = {
        name.removeprefix(version + '/'): info
        for name, info in result['public_files'].items()
        if name not in optional_files and name not in {
            'manifest.json', version + '/chinese-references.json',
            version + '/chinese-supplements.json',
        }
    }
    varying = {
        'version', 'bytes', 'chineseReferenceCount', 'chineseReferenceOnlyCount',
        'chineseCandidateCount', 'chineseSupplementCount', 'chineseSupplementEntryCount',
        'browseIndex', 'browseBlockSize', 'chineseIndex', 'chineseBucketCount',
        'japaneseIndex', 'japaneseBucketCount', 'japaneseEntryCount',
        'japaneseDefinitionCount', 'japaneseCandidateCount', 'japaneseSupplementCount',
        'japaneseReviewedCount', 'japaneseLearning', 'japaneseLearningEntryCount',
        'japaneseLearningNoteCount', 'pitchAccent', 'pitchAccentEntryCount',
        'pitchAccentPatternCount', 'pitchAccentTargetCount',
    }
    result['public_manifest'] = {key: value for key, value in manifest.items() if key not in varying}
    for key in ('chinese_corrections', 'chinese_matching', 'chinese_references',
                'chinese_candidates', 'chinese_supplements'):
        result.pop(key, None)
    return result


def finite(checks, value, label, positive=False):
    checks.require(type(value) in (int, float) and math.isfinite(value)
                   and (value > 0 if positive else value >= 0), label + ': finite timing')


def check_japanese_profile(checks, name, record):
    """Validate profile accounting independently, without importing candidate code."""
    profiles = record.get('audit_profiles', {})
    expected = set() if name == 'baseline' else {'japanese_catalog'}
    checks.require(isinstance(profiles, dict) and set(profiles) == expected,
                   name + ': exact independent profile scope')
    if name == 'baseline':
        # Historical baseline has no Japanese extension and no profile API.
        # Both omitted diagnostics and a new explicit empty map are valid.
        return None
    profile = profiles['japanese_catalog']
    checks.require(isinstance(profile, dict)
                   and set(profile) == {'schema', 'phases_seconds', 'counters', 'total_seconds'}
                   and type(profile['schema']) is int and profile['schema'] == 1,
                   name + ': Japanese profile schema')
    phases, counters = profile['phases_seconds'], profile['counters']
    checks.require(isinstance(phases, dict) and set(phases) == JAPANESE_PROFILE_PHASES,
                   name + ': ten complete Japanese diagnostic phases')
    checks.require(isinstance(counters, dict) and set(counters) == JAPANESE_PROFILE_COUNTERS,
                   name + ': nine complete Japanese work counters')
    for key, seconds in phases.items():
        finite(checks, seconds, name + '/japanese-profile/' + key)
    finite(checks, profile['total_seconds'], name + '/japanese-profile/total')
    worker = record['audit_seconds']['japanese_catalog']
    finite(checks, worker, name + '/japanese-worker')
    checks.require(abs(sum(phases.values()) - profile['total_seconds']) <= 0.000001,
                   name + ': disjoint Japanese phases partition total')
    checks.require(profile['total_seconds'] <= worker + 0.005,
                   name + ': Japanese profile is contained in worker wall')
    checks.require(all(type(value) is int and value >= 0 for value in counters.values()),
                   name + ': strict non-negative integer work counters')
    evidence = record['evidence']
    manifest, files = evidence['public_manifest'], evidence['public_files']
    proof = evidence['japanese_verification']
    checks.require(type(proof['core_entries_checked']) is int
                   and counters['core_entries'] == proof['core_entries_checked']
                   == manifest['entries'] == 219427,
                   name + ': profile visits all proved real-source core entries')
    checks.require(type(proof['source_records_checked']) is int
                   and counters['source_records'] == proof['source_records_checked'],
                   name + ': profile source count equals complete source proof')
    version = manifest['version']
    core_paths = {relative for relative in files if relative.startswith(version + '/entries/')}
    checks.equal(sorted(core_paths), sorted(version + f'/entries/{bucket}.json' for bucket in range(1024)),
                 name + ': complete 1024 real core shards for profile')
    checks.require(counters['core_files_read'] == len(core_paths) == 1024,
                   name + ': profile authenticates every real core shard')
    checks.require(counters['japanese_buckets'] == manifest['japaneseBucketCount'] == 256
                   and proof['file_count'] == 258,
                   name + ': profile visits every Japanese bucket')
    checks.require(counters['source_english_computations'] <= counters['source_pos_computations']
                   <= counters['source_records'], name + ': source derived values bounded to this audit')
    checks.require(counters['target_projection_computations'] <= counters['core_senses']
                   and counters['target_english_computations'] <= counters['core_senses'],
                   name + ': target derived values bounded to visited senses')
    return {'profile_canonical_sha256': digest(profile),
            'total_seconds': profile['total_seconds'], 'phases_seconds': phases,
            'counters': counters,
            'scope': 'Diagnostic work only, already inside Japanese worker and optional group wall; no additional proof authority or wall-time addition.'}


def check_timing(checks, name, record, runtime, workers):
    phases, stages = record['phase_seconds'], record['audit_seconds']
    checks.require(record['workers'] == 2 and type(record['workers']) is int, name + ': production workers')
    checks.require(record['sqlite_source_id'] == runtime['sqlite_source_id'], name + ': SQLite runtime identity')
    checks.require(set(stages) == (BASELINE_STAGES if name == 'baseline' else AUDIT_STAGES), name + ': complete audit stages')
    for scope, values in (('phase', phases), ('audit', stages)):
        for key, value in values.items():
            finite(checks, value, name + '/' + scope + '/' + key)
    finite(checks, phases['cold_build_total'], name + ': cold build', True)
    finite(checks, record['subprocess_wall_seconds'], name + ': subprocess', True)
    profile = check_japanese_profile(checks, name, record)
    checks.require(set(record['audit_groups']) == (set() if name == 'baseline' else {'optional_layers'}), name + ': audit groups')
    grouped = set()
    group_wall = 0
    if name != 'baseline':
        group = record['audit_groups']['optional_layers']
        checks.require(set(group) == {'stages', 'workers', 'wall_seconds'}
                       and group['stages'] == OPTIONAL_STAGES and type(group['workers']) is int
                       and group['workers'] == workers, name + ': optional group configuration')
        finite(checks, group['wall_seconds'], name + ': group wall')
        checks.require(group['wall_seconds'] + 0.005 >= max(stages[s] for s in OPTIONAL_STAGES), name + ': group wall cannot be shorter than a member')
        checks.require(group['wall_seconds'] * workers + 0.01 >= sum(stages[s] for s in OPTIONAL_STAGES), name + ': worker capacity vs elapsed work')
        grouped.update(group['stages'])
        group_wall = group['wall_seconds']
    expected_wall = round(group_wall + sum(value for key, value in stages.items() if key not in grouped), 3)
    checks.require(record['audit_wall_seconds'] == expected_wall, name + ': audit wall must replace overlapping stage sums')
    checks.require(phases['cold_build_total'] + expected_wall <= record['subprocess_wall_seconds'] + 0.25,
                   name + ': cold/audit wall overlap or impossible subprocess total')
    values = record['cache_check_runs_seconds']
    checks.require(isinstance(values, list) and len(values) == 3, name + ': three catalog cache checks')
    for value in values:
        finite(checks, value, name + ': catalog check')
    checks.require(phases['cache_check_median'] == round(statistics.median(values), 3), name + ': catalog check median')
    checks.require(stages['catalog_cache_checks'] + 0.01 >= sum(values), name + ': catalog check audit wall')
    return {'cold_seconds': phases['cold_build_total'],
            'audit_wall_seconds': expected_wall,
            'subprocess_seconds': record['subprocess_wall_seconds'],
            'optional_group_seconds': group_wall,
            'optional_member_seconds': round(sum(stages[s] for s in grouped), 3),
            'japanese_profile': profile}


def repo_identity(repo):
    repo = Path(repo)
    paths = set()
    for pattern in ('requirements*.txt', 'requirements*.lock', 'pyproject.toml', 'uv.lock', 'poetry.lock'):
        paths.update(repo.glob(pattern))
    paths.update(p for p in (repo / 'scripts').rglob('*')
                 if p.is_file() and '__pycache__' not in p.parts and p.suffix not in ('.pyc', '.pyo'))
    if not paths:
        raise Invalid('No producer files found in repository')
    inputs = {p.relative_to(repo).as_posix(): file_info(p) for p in sorted(paths)}
    return {'producer_inputs_sha256': digest(inputs),
            'benchmarks': {name: file_info(repo / 'benchmarks' / name) for name in BENCHMARKS},
            'ci_helpers': {'cache_snapshot.py': file_info(repo / 'ci/cache_snapshot.py')},
            'frozen_lock': file_info(repo / 'ci/frozen-source-pair.json')}


def check_context(checks, context, report, args):
    expected_keys = {'execution_id', 'candidate_producer', 'baseline_producer',
                     'baseline_commit', 'created', 'sources', 'tomoshi_sha256',
                     'code', 'runtime', 'audit_workers'}
    checks.require(set(context) == expected_keys, 'Exact context schema')
    checks.require(context['baseline_commit'] == BASELINE and report['baseline_commit'] == BASELINE, 'Pinned baseline commit')
    checks.require(context['tomoshi_sha256'] == TOMOSHI and context['created'] == '2026-12-07', 'Pinned Tomoshi source/date')
    checks.equal(context['sources'], SOURCES, 'Exact pinned source byte counts and SHA-256')
    for key in ('candidate_producer', 'baseline_producer'):
        checks.require(isinstance(context[key], str) and SHA.fullmatch(context[key]), 'Producer SHA shape: ' + key)
    if args.expected_producer:
        checks.require(context['candidate_producer'] == args.expected_producer, 'Externally supplied producer identity')
    execution = report['execution']
    checks.require(execution['id'] == context['execution_id'], 'Report/seed execution identity')
    match = re.fullmatch(r'(\d+)-(\d+)-([0-9a-f]{40})', context['execution_id'])
    checks.require(match is not None, 'GitHub run-attempt-tested-commit execution identity')
    run_id, attempt, tested_commit = match.groups()
    if args.run_id:
        checks.require(int(run_id) == args.run_id, 'Expected workflow run ID')
    if args.attempt:
        checks.require(int(attempt) == args.attempt, 'Expected workflow run attempt')
    if args.tested_commit:
        checks.require(tested_commit == args.tested_commit, 'Expected actual tested commit (PR merge SHA allowed)')
    checks.require(context['audit_workers'] == 2 and type(context['audit_workers']) is int, 'Exactly two optional audit workers')
    checks.require(set(context['runtime']) == {'python', 'sqlite_source_id'}
                   and all(isinstance(v, str) and v for v in context['runtime'].values()), 'Complete runtime identity')
    checks.require(report['python'] == context['runtime']['python'], 'Report Python identity')
    checks.equal(context['code'], repo_identity(args.repo), 'Exact candidate producer inputs, nine benchmark files, snapshot helper and source lock')
    lock = read_json(Path(args.repo) / 'ci/frozen-source-pair.json')
    checks.require(lock['schema'] == 1 and lock['kind'] == 'source-pair', 'Source lock schema')
    checks.equal(lock['files'], context['sources'], 'Source lock input files')
    checks.require(lock['created'] == context['created'], 'Source lock date')
    checks.equal(report['validation_context'], {
        'kind': 'historical-regression', 'created': context['created'],
        'source_lock_sha256': context['code']['frozen_lock']['sha256'],
        'sources': context['sources'],
    }, 'Report validation context')
    checks.require(report['source_sha256'] == SOURCES['JMdict_NG.gz']['sha256']
                   and report['examples_sha256'] == SOURCES['JMdict_e_NG_examp.gz']['sha256'], 'Report source hashes')
    return {'run_id': int(run_id), 'attempt': int(attempt), 'tested_commit': tested_commit,
            'candidate_producer': context['candidate_producer'], 'runtime': context['runtime']}


def check_cache_snapshot(checks, reference):
    inventory = reference['cache_files']
    checks.require(isinstance(inventory, dict) and len(inventory) == 6, 'Six-file DB cache seed snapshot')
    identities = {layer: set() for layer in LAYERS}
    members = {layer: set() for layer in LAYERS}
    for name, proof in inventory.items():
        match = re.fullmatch(r'(master|examples|chinese)/([0-9a-f]{64})/(database\.sqlite|layer\.json)', name)
        checks.require(match is not None, 'DB snapshot path ' + name)
        layer, key, filename = match.groups()
        identities[layer].add(key)
        members[layer].add(filename)
        check_file_proof(checks, proof, name)
        limit = 1536 * 1024 * 1024 if filename == 'database.sqlite' else 1024 * 1024
        checks.require(proof['bytes'] <= limit, 'DB snapshot file size budget')
    checks.require(all(len(keys) == 1 for keys in identities.values())
                   and all(names == {'database.sqlite', 'layer.json'} for names in members.values()), 'Complete unique DB seed identities')
    return {layer: next(iter(keys)) for layer, keys in identities.items()}


CORE_DIRS = {'entries', 'search', 'levels', 'kana', 'pos', 'browse'}
CORE_SUMMARY = {'entries', 'levelCount', 'chineseCount', 'exampleCount',
                'kanaCounts', 'posCounts', 'browseIndex', 'browseBlockSize'}
DYNAMIC_INPUTS = {
    'scripts/catalog_export.py', 'scripts/chinese_sense_match.py',
    'scripts/chinese_gloss_variants.py', 'scripts/chinese_references.py',
    'scripts/chinese_supplements.py', 'scripts/chinese-supplements.json',
    'scripts/chinese_buckets.py',
}
STAGE_KINDS = {'cold': 'cold-pair', 'db-seed': 'db-seed-pending',
               'seed': 'full-source-seed', **{s: s for s in STAGE_SCENARIOS
                                             if s not in ('cold', 'db-seed', 'seed', 'json-seed')},
               'json-seed': 'json-seed-pending'}
STAGE_EXTRAS = {
    'cold': set(), 'db-seed': {'cache_files'},
    'seed': {'cache_files', 'stage_inputs'},
    'db-cache': {'reference_sha256', 'cache_bytes'},
    'json-seed': {'db_seed_sha256', 'cache_bytes', 'snapshot_sha256'},
    'json-warm': {'reference_sha256', 'cache_bytes', 'snapshot_sha256', 'json_seed_sha256'},
    'json-recovery': {'reference_sha256', 'cache_bytes', 'snapshot_sha256', 'json_seed_sha256'},
}
JOB_STAGES = {
    'cold': 'cold', 'db-seed': 'db-seed', 'seed': 'seed', 'db-cache': 'db-cache',
    'json-seed': 'json-seed', 'json-warm': 'json-cache (json-warm)',
    'json-recovery': 'json-cache (json-recovery)', 'assemble': 'assemble',
}
BUILD_STEP_NAMES = {
    'cold': 'Compare the cold builds sequentially on the same runner',
    'db-seed': 'Build the isolated database seed pending cold-candidate comparison',
    'db-cache': 'Verify the isolated warm and partial database recovery chain',
    'json-seed': 'Build and seal the pending JSON cache snapshot',
    'json-warm': 'Verify the private JSON cache branch',
    'json-recovery': 'Verify the private JSON cache branch',
}
JOB_DEPS = {
    'route': (), 'cold': ('route',), 'db-seed': ('route',),
    'seed': ('route', 'cold', 'db-seed'), 'quality': ('route', 'cold'),
    'db-cache': ('route', 'seed'), 'json-seed': ('route', 'db-seed'),
    'json-cache (json-warm)': ('route', 'seed', 'json-seed'),
    'json-cache (json-recovery)': ('route', 'seed', 'json-seed'),
    'assemble': ('route', 'seed', 'db-cache', 'json-seed',
                 'json-cache (json-warm)', 'json-cache (json-recovery)'),
    'browser': ('route', 'cold'),
    'full-source': ('route', 'cold', 'db-seed', 'seed', 'quality', 'db-cache',
                    'json-seed', 'json-cache (json-warm)',
                    'json-cache (json-recovery)', 'assemble', 'browser'),
}


def artifact_name(prefix, args):
    return f'{prefix}-{args.run_id}-{args.attempt}'


def member_path(root, name, filename):
    path = Path(root) / name / filename
    if not path.is_file():
        raise Missing('Required artifact member absent: ' + str(path))
    return path


def stage_paths(args):
    prefixes = {'cold': ('ci-cold-result', 'cold.json'),
                'db-seed': ('ci-db-seed-result', 'db-seed.json'),
                'seed': ('ci-seed-reference', 'reference.json'),
                'json-snapshot': ('ci-json-snapshot', 'snapshot.json')}
    prefixes.update({stage: ('ci-result-' + stage, 'result.json')
                     for stage in ('db-cache', 'json-seed', 'json-warm', 'json-recovery')})
    result = {stage: member_path(args.artifacts, artifact_name(prefix, args), filename)
              for stage, (prefix, filename) in prefixes.items()}
    folder = Path(args.artifacts) / artifact_name('ci-assembled-diagnostics', args)
    for key, filename in (('report', 'full-build.json'),
                          ('evidence', 'full-build-evidence.json'),
                          ('scenarios', 'full-build-scenarios.json')):
        result[key] = member_path(folder.parent, folder.name, filename)
    return result


def check_stage_records(checks, records, paths, report, metrics, scenarios):
    context = records['seed']['context']
    hashes = {stage: file_info(paths[stage])['sha256']
              for stage in (*STAGE_SCENARIOS, 'json-snapshot')}
    checks.equal(report['execution']['stage_inputs'], hashes,
                 'All eight stage inputs bind the original raw JSON bytes')
    for stage, record in records.items():
        checks.require(isinstance(record, dict)
                       and set(record) == {'schema', 'kind', 'context', 'runs'} | STAGE_EXTRAS[stage]
                       and type(record['schema']) is int and record['schema'] == 3
                       and record['kind'] == STAGE_KINDS[stage], stage + ': exact v3 schema')
        checks.require(isinstance(record['runs'], dict)
                       and set(record['runs']) == set(STAGE_SCENARIOS[stage]),
                       stage + ': exact scenario membership')
        expected_context = ({k: v for k, v in context.items() if k != 'baseline_producer'}
                            if stage in ('db-seed', 'json-seed') else context)
        checks.equal(record['context'], expected_context, stage + ': complete execution/source/code/runtime context')
        if 'reference_sha256' in STAGE_EXTRAS[stage]:
            checks.require(record['reference_sha256'] == hashes['seed'], stage + ': raw seed-reference binding')
        if stage in ('json-warm', 'json-recovery'):
            checks.require(record['json_seed_sha256'] == hashes['json-seed']
                           and record['snapshot_sha256'] == hashes['json-snapshot'],
                           stage + ': same externally bound sealed JSON seed')
        if stage == 'json-seed':
            checks.require(record['db_seed_sha256'] == hashes['db-seed'],
                           'Pending JSON seed binds the exact original DB pending raw bytes')
            checks.require(record['snapshot_sha256'] == hashes['json-snapshot'], 'JSON seed: exact snapshot descriptor binding')
        for name, value in record['runs'].items():
            checks.equal(value['evidence'], scenarios[name], name + ': stage/assembled full evidence')
            expected_metrics = metrics[name]
            if stage == 'json-seed':
                checks.require(value['exact_evidence_matches_uncached'] is None,
                               'Raw pending JSON seed has null comparison authority')
                checks.require(metrics[name]['exact_evidence_matches_uncached'] is True,
                               'Final assembled JSON seed explicitly accepted after cold comparison')
                checks.require(value['actual_evidence_sha256'] == digest(value['evidence'])
                               == digest(records['cold']['runs']['candidate']['evidence']),
                               'Raw pending JSON full proof independently equals the original cold candidate')
                # Only the declared authority field differs. Do not edit the
                # loaded raw record or relax any evidence/metric comparison.
                expected_metrics = {**expected_metrics, 'exact_evidence_matches_uncached': None}
            checks.equal({k: v for k, v in value.items() if k != 'evidence'}, expected_metrics,
                         name + ': stage/assembled complete metrics')
    checks.equal(records['seed']['runs'], {**records['cold']['runs'], **records['db-seed']['runs']},
                 'Joined reference retains original cold pair and previously pending DB seed')
    checks.equal(records['seed']['stage_inputs'], {s: hashes[s] for s in ('cold', 'db-seed')},
                 'Joined reference binds both independent predecessor raw SHA values')
    checks.equal(records['seed']['cache_files'], records['db-seed']['cache_files'],
                 'Joined reference retains the pending DB seed complete snapshot')
    checks.require(set(records['cold']['runs']) & set(records['db-seed']['runs']) == set(),
                   'Disjoint original cold and DB seed build records')
    return hashes


def producer_files(repo):
    repo = Path(repo)
    paths = set()
    for pattern in ('requirements*.txt', 'requirements*.lock', 'pyproject.toml', 'uv.lock', 'poetry.lock'):
        paths.update(repo.glob(pattern))
    paths.update(p for p in (repo / 'scripts').rglob('*')
                 if p.is_file() and '__pycache__' not in p.parts and p.suffix not in ('.pyc', '.pyo'))
    return {p.relative_to(repo).as_posix(): file_info(p)['sha256'] for p in sorted(paths)}


def check_json_snapshot(checks, snapshot, seed, context, db_seed_sha, candidate, db_keys, repo):
    checks.require(isinstance(snapshot, dict)
                   and set(snapshot) == {'schema', 'kind', 'execution_id', 'parent', 'key', 'core', 'files'}
                   and type(snapshot['schema']) is int and snapshot['schema'] == 2
                   and snapshot['kind'] == 'json-core-snapshot', 'JSON snapshot exact descriptor schema')
    parent = snapshot['parent']
    checks.require(isinstance(parent, dict) and set(parent) == {'kind', 'sha256'}
                   and type(parent['kind']) is str and parent['kind'] == 'db-seed-pending'
                   and isinstance(parent['sha256'], str) and SHA.fullmatch(parent['sha256']),
                   'JSON snapshot exact pending DB parent schema')
    checks.require(snapshot['execution_id'] == context['execution_id']
                   and parent['sha256'] == db_seed_sha == seed['db_seed_sha256'],
                   'JSON snapshot and pending JSON seed bind exact execution and original DB raw SHA')
    key, core = snapshot['key'], snapshot['core']
    checks.require(isinstance(key, str) and SHA.fullmatch(key)
                   and key == seed['runs']['json-seed']['export_cache_key'], 'JSON snapshot exact export key')
    checks.require(isinstance(core, dict)
                   and set(core) == {'schema', 'key', 'identity', 'summary', 'summary_sha256', 'files'}
                   and type(core['schema']) is int and core['schema'] == 1 and core['key'] == key,
                   'Actual core-cache manifest schema')
    identity = core['identity']
    expected_identity = {
        'schema': 1, 'kind': 'stable-public-core', 'layers': db_keys,
        'code': {name: value for name, value in producer_files(repo).items() if name not in DYNAMIC_INPUTS},
    }
    checks.equal(identity, expected_identity, 'Snapshot identity independently binds exact source DB layer keys and producer code')
    checks.require(digest(identity) == key, 'Snapshot identity canonical SHA equals key')
    for name in identity['code']:
        checks.require(safe_relative(name), 'Snapshot producer path: ' + name)
    manifest = candidate['public_manifest']
    checks.equal(core['summary'], {name: manifest[name] for name in CORE_SUMMARY},
                 'Snapshot core summary independently equals full audited candidate manifest')
    checks.require(core['summary_sha256'] == digest(core['summary']), 'Snapshot summary canonical SHA')
    version = manifest['version'] + '/'
    expected_payload = {}
    for name, proof in candidate['public_files'].items():
        if not name.startswith(version):
            continue
        relative = name[len(version):]
        parts = PurePosixPath(relative).parts
        if parts and parts[0] in CORE_DIRS:
            checks.require(safe_relative(relative) and len(parts) == 2,
                           'Trusted complete core inventory path: ' + relative)
            expected_payload[relative] = proof
    checks.equal(core['files'], expected_payload,
                 'Every snapshot payload name, byte count and SHA equals prior complete independently audited public proof')
    checks.require(0 < len(core['files']) <= 32768, 'Snapshot complete payload count budget')
    checks.require(sum(p['bytes'] for p in core['files'].values()) <= 750 * 1024 * 1024,
                   'Snapshot complete payload byte budget')
    for name, proof in core['files'].items():
        check_file_proof(checks, proof, 'Snapshot payload ' + name)
        checks.require(proof['bytes'] <= 32 * 1024 * 1024, 'Snapshot per-file byte budget')
    encoded = canonical(core) + b'\n'
    checks.require(0 < len(encoded) <= 8 * 1024 * 1024, 'Snapshot canonical metadata byte budget')
    metadata_proof = {'bytes': len(encoded), 'sha256': hashlib.sha256(encoded).hexdigest()}
    expected_files = {key + '/' + name: proof for name, proof in core['files'].items()}
    expected_files[key + '/core-cache.json'] = metadata_proof
    checks.equal(snapshot['files'], expected_files, 'Complete snapshot inventory includes exact canonical core-cache.json bytes')
    total = sum(p['bytes'] for p in expected_files.values())
    checks.require(type(seed['cache_bytes']) is int and seed['cache_bytes'] == total,
                   'JSON seed measured bytes equal complete sealed snapshot inventory')
    return {'schema': 2, 'parent': parent, 'key': key,
            'file_count': len(expected_files), 'payload_file_count': len(expected_payload),
            'payload_bytes': sum(p['bytes'] for p in expected_payload.values()),
            'total_bytes': total, 'core_manifest': metadata_proof,
            'inventory_canonical_sha256': digest(expected_files),
            'core_payload_canonical_sha256': digest(expected_payload),
            'payloads_match_trusted_full_proof': True,
            'actual_downloaded_snapshot_bytes_rehashed': False,
            'scope': 'Descriptor, complete byte/SHA inventory and code/layer identity verified independently; large current-run snapshot body not downloaded by this verifier.'}


def metadata_rows(path):
    if Path(path).is_dir():
        return [read_json(p) for p in sorted(Path(path).glob('*.metadata.json'))]
    listing = read_json(path)
    return listing['artifacts'] if isinstance(listing, dict) else listing


def exact_metadata(checks, rows, name, args, *, max_bytes=256 * 1024 * 1024):
    matches = [row for row in rows if row.get('name') == name]
    checks.require(len(matches) == 1, 'Unique external artifact metadata: ' + name)
    row = matches[0]
    checks.require(type(row.get('id')) is int and row['id'] > 0 and row.get('expired') is False
                   and type(row.get('size_in_bytes')) is int and 0 < row['size_in_bytes'] <= max_bytes
                   and isinstance(row.get('digest'), str) and re.fullmatch(r'sha256:[0-9a-f]{64}', row['digest']),
                   'External artifact schema/digest/size: ' + name)
    checks.require(row.get('workflow_run', {}).get('id') == args.run_id
                   and row.get('workflow_run', {}).get('head_sha') == args.expected_head,
                   'External artifact run and PR head identity: ' + name)
    return row


def verify_zip(checks, path, metadata, expected, *, max_expanded=256 * 1024 * 1024):
    """Stream every original member and compare exact bytes/SHA, never extract."""
    checks.equal(file_info(path), {'bytes': metadata['size_in_bytes'],
                                  'sha256': metadata['digest'].removeprefix('sha256:')},
                 'Original downloaded ZIP exact GitHub digest: ' + metadata['name'])
    observed = {}
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        checks.require(len(infos) == len(expected) and {item.filename for item in infos} == set(expected),
                       'Original ZIP exact complete member set: ' + metadata['name'])
        checks.require(sum(item.file_size for item in infos) <= max_expanded,
                       'Original ZIP expanded byte budget: ' + metadata['name'])
        for item in infos:
            checks.require(safe_relative(item.filename) and not item.is_dir()
                           and (item.external_attr >> 16 & 0o170000) in (0, stat.S_IFREG)
                           and not (item.flag_bits & 1), 'Safe regular unencrypted ZIP member: ' + item.filename)
            wanted = expected[item.filename]
            if isinstance(wanted, Path):
                wanted = file_info(wanted)
            checks.require(item.file_size == wanted['bytes'], 'Declared ZIP member byte count: ' + item.filename)
            hasher, length = hashlib.sha256(), 0
            with archive.open(item) as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b''):
                    length += len(block)
                    checks.require(length <= wanted['bytes'], 'Expanded ZIP member limit: ' + item.filename)
                    hasher.update(block)
            observed[item.filename] = {'bytes': length, 'sha256': hasher.hexdigest()}
            checks.equal(observed[item.filename], wanted, 'Original ZIP/extracted or sealed bytes: ' + item.filename)
    return observed


def check_run_receipt(checks, path, name, metadata, members):
    value = read_json(path)
    checks.require(set(value) == {'artifact_id', 'name', 'zip_sha256', 'zip_bytes', 'members'},
                   'Internal artifact receipt exact fields: ' + name)
    expected = {'artifact_id': metadata['id'], 'name': name,
                'zip_sha256': metadata['digest'].removeprefix('sha256:'),
                'zip_bytes': metadata['size_in_bytes'], 'members': members}
    checks.equal(value, expected, 'Internal Actions receipt matches independent API/ZIP/member proof: ' + name)
    return value


def check_download_receipt(checks, path, name, metadata, members):
    value = read_json(path)
    fields = {'artifact_id', 'name', 'zip', 'bytes', 'sha256',
              'github_digest', 'github_digest_matches', 'files'}
    checks.require(isinstance(value, dict) and set(value) in (fields, fields | {'downloaded_at'}),
                   'Local download receipt exact fields: ' + name)
    if 'downloaded_at' in value:
        timestamp = value['downloaded_at']
        checks.require(isinstance(timestamp, str) and re.fullmatch(
            r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,9})?(?:Z|[+-]\d{2}:\d{2})', timestamp),
            'Local download receipt ISO timestamp: ' + name)
        try:
            downloaded = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
        except ValueError as error:
            raise Invalid('Local download receipt invalid calendar/time: ' + name) from error
        checks.require(downloaded.tzinfo is not None and downloaded.utcoffset() is not None,
                       'Local download receipt timestamp requires timezone: ' + name)
    checks.require(value['artifact_id'] == metadata['id'] and value['name'] == name
                   and value['zip'] == name + '.zip' and value['bytes'] == metadata['size_in_bytes']
                   and value['sha256'] == metadata['digest'].removeprefix('sha256:')
                   and value['github_digest'] == metadata['digest']
                   and value['github_digest_matches'] is True, 'Local download receipt outer identity: ' + name)
    rows = value['files']
    checks.require(isinstance(rows, list) and len(rows) == len(members)
                   and all(set(row) == {'path', 'bytes', 'sha256'} for row in rows)
                   and len({row['path'] for row in rows}) == len(rows), 'Local download receipt exact member list: ' + name)
    checks.equal({row['path']: {k: row[k] for k in ('bytes', 'sha256')} for row in rows}, members,
                 'Local download receipt independently rehashed members: ' + name)


def check_transport(checks, args, paths, output, snapshot):
    rows = metadata_rows(args.artifact_list)
    specs = {
        'ci-cold-result': {'cold.json': paths['cold']},
        'ci-db-seed-result': {'db-seed.json': paths['db-seed']},
        'ci-seed-reference': {'reference.json': paths['seed']},
        'ci-json-snapshot': {'snapshot.json': paths['json-snapshot']},
    }
    specs.update({'ci-result-' + stage: {'result.json': paths[stage]}
                  for stage in ('db-cache', 'json-seed', 'json-warm', 'json-recovery')})
    seed_folder = Path(args.artifacts) / artifact_name('ci-seed-diagnostics', args)
    assemble_folder = paths['report'].parent
    receipt_paths = {stage: (seed_folder if stage in ('cold', 'db-seed') else assemble_folder)
                    / (stage + '-artifact.json')
                    for stage in ('cold', 'db-seed', 'db-cache', 'json-seed', 'json-warm', 'json-recovery')}
    specs['ci-seed-diagnostics'] = {path.name: path for stage, path in receipt_paths.items()
                                   if stage in ('cold', 'db-seed')}
    specs['ci-assembled-diagnostics'] = {paths[name].name: paths[name]
                                        for name in ('report', 'evidence', 'scenarios')}
    specs['ci-assembled-diagnostics'].update({path.name: path for stage, path in receipt_paths.items()
                                             if stage not in ('cold', 'db-seed')})
    for stage in BUILD_STEP_NAMES:
        folder = Path(args.artifacts) / artifact_name('ci-' + stage + '-diagnostics', args)
        original = paths[stage]
        specs['ci-' + stage + '-diagnostics'] = {
            original.name: member_path(folder.parent, folder.name, original.name),
            'source-pair.json': member_path(folder.parent, folder.name, 'source-pair.json'),
            'hardware.txt': member_path(folder.parent, folder.name, 'hardware.txt'),
            'japanese-source-download.json': member_path(folder.parent, folder.name, 'japanese-source-download.json'),
        }
        checks.equal(file_info(specs['ci-' + stage + '-diagnostics'][original.name]), file_info(original),
                     'Diagnostic/result exact raw bytes: ' + stage)
    transport = {}
    for prefix, expected in specs.items():
        name = artifact_name(prefix, args)
        metadata = exact_metadata(checks, rows, name, args)
        archive = Path(args.archives) / (name + '.zip')
        members = verify_zip(checks, archive, metadata, expected)
        local_receipt = Path(args.archives) / (name + '.receipt.json')
        if local_receipt.exists():
            check_download_receipt(checks, local_receipt, name, metadata, members)
        transport[prefix] = {'artifact_id': metadata['id'], 'name': name,
                             'zip_bytes': metadata['size_in_bytes'],
                             'zip_sha256': metadata['digest'].removeprefix('sha256:'),
                             'member_count': len(members),
                             'member_inventory_canonical_sha256': digest(members)}
    for stage, path in receipt_paths.items():
        prefix = {'cold': 'ci-cold-result', 'db-seed': 'ci-db-seed-result'}.get(stage, 'ci-result-' + stage)
        name = artifact_name(prefix, args)
        meta = exact_metadata(checks, rows, name, args)
        expected = {member: file_info(path) for member, path in specs[prefix].items()}
        check_run_receipt(checks, path, name, meta, expected)
    if args.json_state_zip:
        name = artifact_name('ci-json-seed-state', args)
        metadata = exact_metadata(checks, rows, name, args, max_bytes=1024 * 1024 * 1024)
        expected = {'export-core/' + relative: value for relative, value in snapshot['files'].items()}
        expected['snapshot.json'] = file_info(paths['json-snapshot'])
        verified = verify_zip(checks, args.json_state_zip, metadata, expected,
                              max_expanded=1024 * 1024 * 1024)
        output['json_snapshot']['actual_downloaded_snapshot_bytes_rehashed'] = True
        output['json_snapshot']['scope'] = 'Descriptor and every payload/metadata byte in the actual current-run ZIP independently rehashed.'
        transport['ci-json-seed-state'] = {'artifact_id': metadata['id'], 'name': name,
            'zip_bytes': metadata['size_in_bytes'], 'zip_sha256': metadata['digest'].removeprefix('sha256:'),
            'member_count': len(verified), 'member_inventory_canonical_sha256': digest(verified)}
    output['transport'] = transport
    output['all_required_small_artifact_zip_bytes_verified'] = True
    output['internal_run_receipt_count'] = len(receipt_paths)
    checks.section('All required original small ZIP/API digests, exact members and six internal Actions receipts')


def moment(value):
    if not isinstance(value, str):
        raise Invalid('Missing ISO timestamp')
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def job_steps(job):
    return {step['name']: step for step in job['steps']}


def check_workflow(checks, args, context, metrics, output):
    workflow = read_json(args.workflow_run)
    checks.require(workflow['id'] == args.run_id and workflow['run_attempt'] == args.attempt,
                   'External workflow exact run and attempt')
    checks.require(workflow['status'] == 'completed' and workflow['conclusion'] == 'success',
                   'External workflow must have completed successfully')
    checks.require(workflow['head_sha'] == args.expected_head, 'External workflow PR head commit')
    merge = read_json(args.tested_metadata)
    checks.require(merge['sha'] == args.tested_commit and merge['tree']['sha'] == args.expected_tree,
                   'Independent tested merge commit/tree metadata')
    checks.require(args.expected_head in {parent['sha'] for parent in merge['parents']},
                   'Tested merge has exact PR head parent')
    local = subprocess.run(['git', '-C', str(args.repo), 'rev-parse', 'HEAD^{tree}'],
                           capture_output=True, text=True, check=True).stdout.strip()
    checks.require(local == args.expected_tree, 'Local checker reads exact tested tree')
    clean = subprocess.run(['git', '-C', str(args.repo), 'diff', '--exit-code', 'HEAD', '--',
                            'scripts', 'benchmarks', 'ci', '.github/workflows/data-build-performance.yml',
                            '.github/actions/verified-build-inputs', 'requirements.txt'],
                           capture_output=True, text=True)
    checks.require(clean.returncode == 0, 'No tracked changes in checked producer/benchmark/helper/workflow inputs')
    job_data = read_json(args.jobs)
    job_list = job_data['jobs'] if isinstance(job_data, dict) else job_data
    selected = [job for job in job_list if job.get('run_attempt') == args.attempt]
    checks.require(len(selected) == len(JOB_DEPS) and {job['name'] for job in selected} == set(JOB_DEPS),
                   'Exact twelve required successful DAG jobs including both JSON matrix branches')
    jobs = {job['name']: job for job in selected}
    summary = {}
    for name, job in jobs.items():
        checks.require(job['run_id'] == args.run_id and job['head_sha'] == args.expected_head
                       and job['status'] == 'completed' and job['conclusion'] == 'success',
                       'Job success and run/attempt/head identity: ' + name)
        start, end = moment(job['started_at']), moment(job['completed_at'])
        checks.require(end >= start, 'Monotonic job interval: ' + name)
        for parent in JOB_DEPS[name]:
            checks.require(start >= moment(jobs[parent]['completed_at']),
                           'Observed prerequisite completes before dependent starts: ' + parent + ' -> ' + name)
        summary[name] = {key: job.get(key) for key in ('id', 'runner_id', 'runner_name', 'started_at', 'completed_at')}
        summary[name]['wall_seconds'] = (end - start).total_seconds()
    checks.require(jobs['cold']['runner_id'] != jobs['db-seed']['runner_id'],
                   'DB seed does not contend on the measured cold-pair runner')
    checks.require(jobs['json-cache (json-warm)']['runner_id'] != jobs['json-cache (json-recovery)']['runner_id'],
                   'Warm and recovery execute in distinct runner jobs')
    cold_start, cold_end = (moment(jobs['cold'][key]) for key in ('started_at', 'completed_at'))
    json_start, json_end = (moment(jobs['json-seed'][key]) for key in ('started_at', 'completed_at'))
    overlap = max(0.0, (min(cold_end, json_end) - max(cold_start, json_start)).total_seconds())
    if overlap:
        checks.require(jobs['cold']['runner_id'] != jobs['json-seed']['runner_id'],
                       'Early JSON seed cannot contend on the measured cold-pair runner')
    for stage, title in BUILD_STEP_NAMES.items():
        job = jobs[JOB_STAGES[stage]]
        step = job_steps(job)[title]
        checks.require(step['conclusion'] == 'success', 'Actual benchmark step success: ' + stage)
        seconds = (moment(step['completed_at']) - moment(step['started_at'])).total_seconds()
        cumulative = sum(metrics[name]['subprocess_wall_seconds'] for name in STAGE_SCENARIOS[stage])
        checks.require(cumulative <= seconds + 2, 'Recorded build subprocesses fit actual job step interval: ' + stage)
        summary[JOB_STAGES[stage]]['benchmark_step_seconds'] = seconds
        summary[JOB_STAGES[stage]]['build_subprocess_cumulative_seconds'] = round(cumulative, 3)
    for title in ('Evaluate fixed Japanese matching cases on the sealed candidate',
                  'Screen original and revised Chinese glosses',
                  'Audit missing senses and generate next translation batch',
                  'Measure exact sense example coverage on the sealed candidate'):
        checks.require(job_steps(jobs['quality'])[title]['conclusion'] == 'success',
                       'Relocated mandatory quality step success: ' + title)
    earliest = min(moment(job['started_at']) for job in selected)
    latest = max(moment(job['completed_at']) for job in selected)
    output['github_run'] = {key: workflow.get(key) for key in
                            ('id', 'run_attempt', 'head_sha', 'html_url', 'status', 'conclusion',
                             'run_started_at', 'updated_at')}
    output['code_identity'] = {'pr_head': args.expected_head, 'tested_merge': args.tested_commit,
                               'tested_tree': args.expected_tree, 'context': context['code']}
    output['job_timing'] = {'jobs': summary,
        'all_job_wall_seconds_sum': sum(item['wall_seconds'] for item in summary.values()),
        'observed_job_envelope_seconds': (latest - earliest).total_seconds(),
        'job_envelope_start': earliest.isoformat(), 'job_envelope_end': latest.isoformat(),
        'workflow_from_run_start_to_last_job_seconds': (latest - moment(workflow['run_started_at'])).total_seconds(),
        'scope': 'Job envelope and workflow-start interval are elapsed observations. Sum of job walls and nine subprocess walls are cumulative work; neither is workflow elapsed or an expense estimate.'}
    output['early_json_seed_observation'] = {
        'db_seed_completed_at': jobs['db-seed']['completed_at'],
        'json_seed_started_at': jobs['json-seed']['started_at'],
        'json_seed_completed_at': jobs['json-seed']['completed_at'],
        'cold_completed_at': jobs['cold']['completed_at'],
        'formal_reference_completed_at': jobs['seed']['completed_at'],
        'json_seed_started_before_cold_completed': json_start < cold_end,
        'json_seed_started_before_formal_reference_completed': json_start < moment(jobs['seed']['completed_at']),
        'cold_json_seed_job_window_overlap_seconds': overlap,
        'scope': 'Observed job windows only; queue/setup/download time is included. An early-capable DAG may still queue later, so overlap is recorded rather than assumed or required.'}
    checks.section('Twelve successful jobs, dependency order, distinct concurrent runners and mandatory quality steps')
    return jobs


def read_logs(root):
    found = {}
    for path in sorted(Path(root).glob('*.log')):
        raw = path.read_text(encoding='utf-8-sig')
        records = []
        for line in raw.splitlines():
            match = re.match(r'^(\d{4}-\d\d-\d\dT\S+Z) (.*)$', line)
            if match:
                records.append({'timestamp': match[1], 'text': match[2]})
        labels = [row['text'].removeprefix('Complete job name: ') for row in records
                  if row['text'].startswith('Complete job name: ')]
        if len(labels) == 1:
            if labels[0] in found:
                raise Invalid('Duplicate downloaded job logs for: ' + labels[0])
            found[labels[0]] = {'path': path, 'records': records, 'raw': raw}
    return found


def check_logs(checks, args, jobs, context, paths, metrics, stage_hashes, output):
    logs = read_logs(args.logs)
    summary = {}
    phase_rows = {}
    acceptance_events = {}
    for stage, job_name in JOB_STAGES.items():
        if job_name not in logs:
            raise Missing('Required original job log absent: ' + job_name)
        log = logs[job_name]
        rows = log['records']
        checks.require(any(args.tested_commit == row['text'].strip() for row in rows),
                       'Log actual checkout matches tested merge: ' + stage)
        environment = {}
        objects, completions, rejects = [], [], []
        for index, row in enumerate(rows):
            text = row['text']
            match = re.match(r'^  ([A-Z_0-9]+): (.+)$', text)
            if match:
                environment.setdefault(match[1], set()).add(match[2])
            completed = re.match(r'^Completed (.+?) (\{.*\})$', text)
            if completed:
                completions.append({'index': index, 'timestamp': row['timestamp'],
                                    'repo': completed[1], 'phase_seconds': json.loads(completed[2])})
            if text.startswith('Export cache rejected: '):
                rejects.append({'index': index, 'timestamp': row['timestamp'], 'reason': text})
            if text.startswith('{'):
                try:
                    value = json.loads(text)
                except json.JSONDecodeError:
                    continue
                if isinstance(value, dict):
                    objects.append({'index': index, 'timestamp': row['timestamp'], 'value': value})
        expected_env = {'EXECUTION_ID': context['execution_id']}
        if stage in ('cold', 'db-seed', 'db-cache', 'json-seed', 'json-warm', 'json-recovery'):
            expected_env['PRODUCER'] = context['candidate_producer']
        if stage == 'cold':
            expected_env['BASELINE_PRODUCER'] = context['baseline_producer']
        if stage == 'seed':
            expected_env.update(COLD_SHA256=stage_hashes['cold'], DB_SEED_SHA256=stage_hashes['db-seed'])
        if stage == 'json-seed':
            expected_env['DB_SEED_SHA256'] = stage_hashes['db-seed']
            checks.require('STATE_SHA256' not in environment,
                           'Early JSON seed receives no strict-reference environment binding')
        if stage in ('db-cache', 'json-warm', 'json-recovery', 'assemble'):
            expected_env['STATE_SHA256'] = stage_hashes['seed']
        if stage in ('json-warm', 'json-recovery', 'assemble'):
            expected_env.update(JSON_SEED_SHA256=stage_hashes['json-seed'],
                                JSON_SNAPSHOT_SHA256=stage_hashes['json-snapshot'])
        if stage in ('json-warm', 'json-recovery'):
            expected_env['STAGE'] = stage
        for name, expected in expected_env.items():
            checks.require(environment.get(name) == {expected},
                           'Actual job environment external binding: ' + stage + '/' + name)
        expected_scenarios = STAGE_SCENARIOS.get(stage, SCENARIOS)
        expected_builds = expected_scenarios if stage in BUILD_STEP_NAMES else ()
        checks.require(len(completions) == len(expected_builds), 'Exact real subprocess completion count: ' + stage)
        for name, completed in zip(expected_builds, completions):
            checks.equal(completed['phase_seconds'], metrics[name]['phase_seconds'],
                         'Actual chronological subprocess log equals result phases: ' + name)
        if stage == 'cold':
            checks.require(completions[0]['repo'] == completions[1]['repo'] + '/baseline',
                           'Cold pair uses baseline child checkout then candidate on the same job')
        approvals = [item for item in objects if item['value'].get('stage') == 'json-seed-acceptance']
        if stage in ('json-warm', 'json-recovery', 'assemble'):
            checks.require(len(approvals) == 1, 'One independent pending JSON acceptance in ' + stage)
            checks.equal(approvals[0]['value'], {
                'stage': 'json-seed-acceptance', 'comparison': 'exact-cold-reference',
                'db_seed_sha256': stage_hashes['db-seed'],
                'json_seed_sha256': stage_hashes['json-seed'],
                'reference_sha256': stage_hashes['seed'],
                'evidence_sha256': PRIOR_DIGESTS['candidate'],
            }, 'Actual consumer/assemble acceptance binds complete cold proof and both original parents: ' + stage)
            job = jobs[job_name]
            checks.require(moment(job['started_at']) <= moment(approvals[0]['timestamp'])
                           <= moment(job['completed_at']).replace(microsecond=999999),
                           'Pending acceptance event lies inside its actual job: ' + stage)
            if completions:
                checks.require(approvals[0]['index'] < completions[0]['index'],
                               'Cold-reference acceptance precedes any consumer completion: ' + stage)
            if rejects:
                checks.require(approvals[0]['index'] < rejects[0]['index'],
                               'Cold-reference acceptance precedes deliberate recovery injection: ' + stage)
            acceptance_events[stage] = {'timestamp': approvals[0]['timestamp'],
                                        'job_id': job['id'], **approvals[0]['value']}
        else:
            checks.require(not approvals, 'No premature JSON comparison authority in ' + stage)
        if stage == 'assemble':
            relevant = [item for item in objects if item['value'].get('equivalent') is True
                        and 'report' in item['value'] and 'scenarios' in item['value']]
            checks.require(len(relevant) == 1, 'One actual final assemble success record')
            checks.equal(relevant[0]['value'], {'equivalent': True, 'scenarios': list(SCENARIOS),
                                               'report': file_info(paths['report'])},
                         'Actual final assemble log binds all scenarios and report raw bytes')
        else:
            relevant = [item for item in objects if item['value'].get('stage') == stage]
            checks.require(len(relevant) == 1, 'One actual coordinator completion record: ' + stage)
            expected = {'stage': stage, 'scenarios': list(expected_scenarios)}
            if stage == 'db-seed':
                expected = {'stage': stage, 'comparison': 'pending-cold-reference'}
            expected['reference' if stage == 'seed' else 'result'] = file_info(paths[stage])
            if stage == 'json-seed':
                expected['comparison'] = 'pending-cold-reference'
                expected['snapshot'] = file_info(paths['json-snapshot'])
            checks.equal(relevant[0]['value'], expected, 'Actual coordinator result/descriptor byte binding: ' + stage)
            if completions:
                checks.require(completions[-1]['index'] < relevant[0]['index'],
                               'Coordinator publishes only after real subprocess completion: ' + stage)
        if approvals:
            checks.require(approvals[0]['index'] < relevant[0]['index'],
                           'Pending acceptance precedes final result publication: ' + stage)
        if stage == 'json-recovery':
            checks.require([row['reason'] for row in rejects] == [
                'Export cache rejected: core file set mismatch',
                'Export cache rejected: core checksum mismatch'],
                'Exactly one real missing-file rejection followed by one real checksum rejection')
            checks.require(rejects[0]['index'] < completions[0]['index'] < rejects[1]['index']
                           < completions[1]['index'] < relevant[0]['index'],
                           'Continuous missing recovery completes before corrupt recovery begins')
            checks.require(completions[0]['repo'] == completions[1]['repo'],
                           'Sequential recovery uses one candidate checkout and job')
        else:
            checks.require(not rejects, 'No unexpected JSON cache rejection outside recovery chain: ' + stage)
        if stage in BUILD_STEP_NAMES:
            title = BUILD_STEP_NAMES[stage]
            step = job_steps(jobs[job_name])[title]
            for row in completions:
                checks.require(moment(step['started_at']) <= moment(row['timestamp'])
                               <= moment(step['completed_at']).replace(microsecond=999999),
                               'Logged subprocess completion lies inside actual benchmark step: ' + stage)
        summary[stage] = {'path': str(log['path'].resolve()), **file_info(log['path']),
                          'job_id': jobs[job_name]['id'], 'completed_builds': list(expected_builds),
                          'completion_timestamps': [row['timestamp'] for row in completions],
                          'cache_rejections': rejects,
                          'external_environment_bindings': expected_env}
        phase_rows[stage] = completions
    output['job_logs'] = summary
    checks.require(set(acceptance_events) == {'json-warm', 'json-recovery', 'assemble'},
                   'Both consumers and final assembly separately accept the original pending JSON proof')
    output['pending_json_acceptance']['original_log_acceptance_events'] = acceptance_events
    output['continuous_recovery'] = {
        'verified': True, 'same_job': JOB_STAGES['json-recovery'],
        'job_id': jobs[JOB_STAGES['json-recovery']]['id'],
        'sequence': ['missing-file rejection', 'json-missing full build completion',
                     'checksum rejection', 'json-corrupt full build completion'],
        'scope': 'Observed original job rejection/completion sequence, exact raw result bindings and checked code establish the continuous chain. Logs do not contain syscall tracing or an inode dump.'}
    checks.section('Original logs: nine exact builds, three independent pending acceptances, external SHA environments and continuous missing-then-corrupt recovery')


def check_diagnostics(checks, args, context, output):
    expected_source = {'schema': 1, 'files': {name: {'created': context['created'], **value}
                                           for name, value in SOURCES.items()},
                       'created': context['created'], 'source': 'EDRDG official HTTPS'}
    diagnostics = {}
    for stage in BUILD_STEP_NAMES:
        folder = Path(args.artifacts) / artifact_name('ci-' + stage + '-diagnostics', args)
        source = folder / 'source-pair.json'
        checks.equal(read_json(source), expected_source, 'Original verified source-pair diagnostic: ' + stage)
        hardware = folder / 'hardware.txt'
        raw = hardware.read_text(encoding='utf-8')
        model = re.search(r'^\s*Model name:\s*(.+)$', raw, re.MULTILINE)
        count = re.search(r'^CPU\(s\):\s*(\d+)$', raw, re.MULTILINE)
        checks.require(model is not None and count is not None and int(count[1]) > 0,
                       'Actual lscpu hardware diagnostic: ' + stage)
        diagnostics[stage] = {'cpu_model': model[1].strip(), 'visible_vcpus': int(count[1]),
                               'hardware_file': file_info(hardware), 'source_pair_file': file_info(source)}
    output['hardware'] = diagnostics
    checks.section('Exact source-pair diagnostics and actual per-build-job CPU observations')


def check_catalog(checks, root, candidate, producer, output):
    root = Path(root)
    inventory = candidate['public_files']
    actual = set()
    for path in root.rglob('*'):
        checks.require(not path.is_symlink(), 'No symbolic links in supplied catalog')
        if path.is_file():
            actual.add(path.relative_to(root).as_posix())
        else:
            checks.require(path.is_dir(), 'Regular catalog entry type')
    checks.require(actual == set(inventory) | {'catalog-integrity.json'}, 'Actual catalog exact sealed inventory member set')
    total = 0
    for name, proof in inventory.items():
        observed = file_info(root / name)
        checks.equal(observed, proof, 'Actual public file bytes: ' + name)
        total += observed['bytes']
    enriched = dict(candidate['public_manifest'])
    aggregate = enriched.pop('bytes')
    checks.require(type(aggregate) is int and aggregate == total, 'Known exporter aggregate byte metadata')
    checks.equal(read_json(root / 'manifest.json'), enriched,
                 'Actual disk manifest exact object; only verified exporter return aggregate metadata excluded')
    seal = read_json(root / 'catalog-integrity.json')
    checks.equal(seal, {'schema': 1, 'producer': producer, 'files': inventory}, 'Actual final seal, producer and complete inventory')
    output['catalog'] = {'public_files': len(inventory), 'public_bytes': total,
                          'manifest': file_info(root / 'manifest.json'),
                          'integrity': file_info(root / 'catalog-integrity.json'),
                          'actual_public_file_bytes_rehashed': True}


def verify(args, checks, output):
    paths = stage_paths(args)
    report = read_json(paths['report'])
    evidence, scenarios = read_json(paths['evidence']), read_json(paths['scenarios'])
    for field, name, expected_keys in (
        ('actual_and_normalized_evidence', 'evidence', {'file', 'sha256'}),
        ('scenario_evidence', 'scenarios', {'file', 'sha256', 'digests'}),
    ):
        value = report[field]
        checks.require(set(value) == expected_keys and value['file'] == paths[name].name,
                       'Exact assembled evidence sidecar schema: ' + name)
        checks.require(value['sha256'] == file_info(paths[name])['sha256'], 'Raw assembled evidence sidecar SHA: ' + name)
    checks.require(set(evidence) == {'baseline', 'candidate'} and set(scenarios) == set(SCENARIOS),
                   'Exactly two cold comparison proofs and nine scenario proofs')
    checks.require(set(report['runs']) == {'baseline', 'candidate'}
                   and set(report['layer_cache_scenarios']) == {'seed', 'warm', 'partial'}
                   and set(report['export_cache_scenarios']) == {'seed', 'warm', 'missing', 'corrupt'},
                   'Exactly nine report metric records')
    metrics = {**report['runs'],
               **{'db-' + name: value for name, value in report['layer_cache_scenarios'].items()},
               **{'json-' + name: value for name, value in report['export_cache_scenarios'].items()}}
    records = {stage: read_json(paths[stage]) for stage in STAGE_SCENARIOS}
    context = records['seed']['context']
    identity = check_context(checks, context, report, args)
    output['identity'] = identity
    prior_reference = read_json(args.prior_reference)
    checks.require(file_info(args.prior_reference)['sha256'] == PRIOR_REFERENCE_SHA256,
                   'Pinned original previous seed-reference raw SHA from accepted run 48479413586')
    for key in ('candidate_producer', 'baseline_producer', 'baseline_commit', 'created',
                'sources', 'tomoshi_sha256', 'runtime'):
        checks.equal(context[key], prior_reference['context'][key], 'Same prior full-data provenance/runtime: ' + key)
    checks.equal(context['code']['producer_inputs_sha256'],
                 prior_reference['context']['code']['producer_inputs_sha256'],
                 'Unchanged complete production input digest versus previous accepted execution')
    stage_hashes = check_stage_records(checks, records, paths, report, metrics, scenarios)
    db_keys = check_cache_snapshot(checks, records['seed'])
    checks.equal(records['seed']['cache_files'], prior_reference['cache_files'],
                 'Actual current DB seed complete six-file byte/SHA inventory equals previous accepted seed')
    output['db_seed_keys'] = db_keys
    output['db_seed_inventory_matches_prior'] = True
    checks.section('Eight original stage SHA bindings, pending DB/JSON parents, strict reference join and all execution contexts')

    prior = read_json(args.prior_evidence)
    checks.require(set(prior) == {'baseline', 'candidate'}, 'Prior full proof pair schema')
    prior_digests = {name: digest(value) for name, value in prior.items()}
    checks.equal(prior_digests, PRIOR_DIGESTS, 'Externally pinned previous real baseline/candidate canonical digests')
    for name in ('baseline', 'candidate'):
        checks.equal(prior_reference['runs'][name]['evidence'], prior[name], 'Prior reference/actual proof pair: ' + name)
    actual_digests = {name: digest(value) for name, value in scenarios.items()}
    checks.equal(report['scenario_evidence']['digests'], actual_digests, 'All nine canonical digest bindings')
    for name in SCENARIOS:
        expected = prior['baseline' if name == 'baseline' else 'candidate']
        check_proof(checks, scenarios[name], expected, name)
        manifest, files = scenarios[name]['public_manifest'], scenarios[name]['public_files']
        checks.equal(metrics[name]['public_summary'], {
            **{key: manifest[key] for key in ('created', 'snapshot', 'entries', 'version')},
            'files': len(files), 'bytes': sum(proof['bytes'] for proof in files.values()),
        }, name + ': independently recomputed full public summary')
    for name in ('baseline', 'candidate'):
        checks.equal(evidence[name], scenarios[name], 'Original cold evidence/assembled proof: ' + name)
    checks.equal(comparison_core(evidence['baseline']), comparison_core(evidence['candidate']),
                 'Independently projected normalized original core equivalence')
    for field in ('chinese_references_normalized', 'chinese_candidates_normalized'):
        checks.equal(evidence['baseline'][field], evidence['candidate'][field], 'Independent existing Chinese proof equality: ' + field)
    checks.require(report['equivalent'] is True and report['different'] == [], 'Actual report equivalence conclusion')
    checks.require(report['export_cache_expected_evidence_sha256'] == PRIOR_DIGESTS['candidate'],
                   'Expected cached candidate complete canonical digest')
    checks.require(report['public_file_count'] == len(evidence['baseline']['public_files'])
                   and report['candidate_public_file_count'] == len(evidence['candidate']['public_files']), 'Cold pair public file counts')
    for report_key, proof_key in {
        'reference_extension': 'chinese_references', 'candidate_extension': 'chinese_candidates',
        'supplement_extension': 'chinese_supplements', 'correction_verification': 'chinese_corrections',
        'matching_verification': 'chinese_matching', **{key: key for key in OPTIONAL_PROOFS},
    }.items():
        checks.equal(report[report_key], evidence['candidate'][proof_key], 'Full candidate proof summary: ' + report_key)
    for key in ('master', 'examples', 'chinese_sidecar', 'translation_statuses', 'note_statuses'):
        checks.equal(report[key], evidence['baseline'][key], 'Full baseline proof summary: ' + key)
    checks.section('Nine unchanged complete deterministic proofs: one original baseline and eight exact candidate audits')

    candidate = evidence['candidate']
    for proof_name, info_key, relative in (
        ('japanese_verification', 'editorial_registry', 'scripts/japanese-supplements.json'),
        ('japanese_learning_verification', 'registry', 'scripts/japanese-learning.json'),
        ('japanese_learning_verification', 'parent_editorial_registry', 'scripts/japanese-supplements.json'),
        ('pitch_accent_verification', 'source', 'scripts/pitch-accent-source.json'),
        ('pitch_accent_verification', 'excerpt', 'scripts/pitch-accent-unidic.json'),
    ):
        checks.equal(candidate[proof_name][info_key], file_info(Path(args.repo) / relative),
                     'Independently hashed optional source registry: ' + relative)
    snapshot = read_json(paths['json-snapshot'])
    output['json_snapshot'] = check_json_snapshot(checks, snapshot, records['json-seed'], context,
                                                 stage_hashes['db-seed'], candidate, db_keys, args.repo)
    output['pending_json_acceptance'] = {
        'stage_schema': 3, 'snapshot_schema': 2,
        'raw_kind': records['json-seed']['kind'],
        'raw_comparison_authority': records['json-seed']['runs']['json-seed']['exact_evidence_matches_uncached'],
        'assembled_comparison_authority': metrics['json-seed']['exact_evidence_matches_uncached'],
        'db_pending_raw_sha256': stage_hashes['db-seed'],
        'json_pending_raw_sha256': stage_hashes['json-seed'],
        'snapshot_raw_sha256': stage_hashes['json-snapshot'],
        'formal_reference_raw_sha256': stage_hashes['seed'],
        'complete_evidence_sha256': digest(records['json-seed']['runs']['json-seed']['evidence']),
        'pending_context_excludes_baseline_producer': True,
        'pending_record_excludes_formal_reference': True,
        'complete_raw_pending_proof_equals_cold_candidate_and_prior': True,
        'scope': 'Original raw pending bytes remain null; only the assembled in-memory summary marks true. Complete proof, all other metrics, actual consumer log events and exact parent SHA links are independently checked.'}
    checks.section('Actual JSON descriptor: complete payload inventory, canonical metadata and source/code/layer identity')

    matrix = {}
    for name, value in metrics.items():
        expected_db = dict.fromkeys(LAYERS, name not in ('baseline', 'candidate', 'db-seed'))
        if name == 'db-partial':
            expected_db['examples'] = False
        checks.equal(value['layer_reuse'], expected_db, name + ': precise DB hit/miss matrix')
        if name.startswith('json-'):
            checks.require(value['export_cache_reuse'] is (name == 'json-warm'), name + ': exact JSON hit/miss')
            checks.require(value['export_cache_key'] == snapshot['key'], name + ': same sealed JSON seed key')
            checks.require(value['actual_evidence_sha256'] == actual_digests[name]
                           and value['exact_evidence_matches_uncached'] is True, name + ': actual recovered complete proof binding')
        else:
            unused = value['export_cache_reuse'] is None if name == 'baseline' else value['export_cache_reuse'] is False
            checks.require(unused and value['export_cache_key'] is None, name + ': JSON cache unused')
        matrix[name] = {'database': value['layer_reuse'], 'json': value['export_cache_reuse']}
    expected_db_bytes = {layer: sum(proof['bytes'] for name, proof in records['seed']['cache_files'].items()
                                  if name.startswith(layer + '/')) for layer in LAYERS}
    checks.equal(report['layer_cache_bytes'], records['db-cache']['cache_bytes'], 'DB branch/assembled bytes')
    checks.equal(report['layer_cache_bytes'], expected_db_bytes, 'Recovered DB layer byte counts equal original sealed seed')
    for stage in ('json-seed', 'json-warm', 'json-recovery'):
        checks.require(type(records[stage]['cache_bytes']) is int
                       and records[stage]['cache_bytes'] == output['json_snapshot']['total_bytes'],
                       stage + ': complete same-size recovered JSON snapshot')
    checks.require(report['export_cache_bytes'] == output['json_snapshot']['total_bytes'], 'Assembled JSON byte count')
    output['cache_recovery'] = {'matrix': matrix, 'db_partial_recoveries': 1,
        'json_missing_recoveries': 1, 'json_corrupt_recoveries': 1,
        'total_recoveries': 3, 'json_warm_hits': 1, 'json_initial_seeds': 1,
        'candidate_proofs_exact_after_all_recoveries': True}
    checks.section('Exact DB/JSON reuse matrix, sole warm hit and three complete recovery proofs')

    checks.equal(report['execution'], {
        'id': context['execution_id'], 'topology': 'early-json-seed',
        'builds': 9, 'candidate_independent_audits': 8, 'audit_workers': 2,
        'same_runner_cold_pair': True, 'cache_speedup_comparison': False,
        'stage_inputs': stage_hashes}, 'Exact execution topology and measurement boundaries')
    checks.require('layer_cache_reduction_percent' not in report and 'export_cache_reduction_percent' not in report,
                   'No unsupported cross-job cache speedup percentage')
    # Assembled metrics store complete proofs in the separately SHA-bound sidecar.
    # Reattach that already verified proof in a new view; keep raw metrics intact.
    timing = {name: check_timing(checks, name, {**metrics[name], 'evidence': scenarios[name]},
                                 context['runtime'], 2) for name in SCENARIOS}
    before, after = metrics['baseline']['phase_seconds'], metrics['candidate']['phase_seconds']
    reductions = {key: round(100 * (before[key] - after[key]) / before[key], 2)
                  for key in before if key in after and before[key] > 0}
    checks.equal(report['reduction_percent'], reductions, 'Actual same-runner cold pair reduction arithmetic')
    output['timings'] = timing
    output['timing_totals'] = {
        'subprocess_cumulative_work_seconds': round(sum(v['subprocess_seconds'] for v in timing.values()), 3),
        'audit_cumulative_wall_seconds': round(sum(v['audit_wall_seconds'] for v in timing.values()), 3),
        'same_runner_cold_reduction_percent': reductions['cold_build_total'],
        'scope': 'Nine subprocess/audit sums are cumulative work; cross-job cache observations have no speedup claim.'}
    checks.section('All audit stages, eight complete Japanese diagnostic profiles, optional worker group walls, non-overlapping timing and 27 catalog checks')

    check_transport(checks, args, paths, output, snapshot)
    jobs = check_workflow(checks, args, context, metrics, output)
    check_logs(checks, args, jobs, context, paths, metrics, stage_hashes, output)
    check_diagnostics(checks, args, context, output)
    if args.catalog:
        check_catalog(checks, args.catalog, candidate, context['candidate_producer'], output)
    else:
        output['unverified'].append('Actual newly published public catalog body was not supplied to this invocation; all nine complete inventories exactly match the trusted prior full proof.')
    if not args.json_state_zip:
        output['unverified'].append('Current-run large JSON state body was not downloaded locally. Every descriptor payload byte/SHA equals the trusted full candidate inventory; complete payload checks by formal consumers are bound through checked helper/benchmark code and successful job results.')
    output['unverified'].append('Current-run raw DB state files were not downloaded; exact six-file sealed inventory and DB keys are bound through pending seed, joined reference, consumers and canonical full audits.')
    output['unverified'].append('This artifact verifier compares opaque DB/learning subset digests to the prior exact full proof. It does not rerun the expensive original content audits or browser semantic assertions.')
    output['proofs'] = {'scenario_count': 9, 'candidate_complete_audit_count': 8,
                        'canonical_digests': actual_digests, 'trusted_prior_digests': prior_digests,
                        'source_entries': candidate['public_manifest']['entries'],
                        'candidate_public_files': len(candidate['public_files']),
                        'candidate_public_bytes': sum(p['bytes'] for p in candidate['public_files'].values()),
                        'optional_file_counts': {name: candidate[name]['file_count'] for name in OPTIONAL_PROOFS}}
    input_paths = {**paths, 'workflow_run': args.workflow_run, 'jobs': args.jobs,
                   'tested_commit_metadata': args.tested_metadata, 'prior_evidence': args.prior_evidence,
                   'prior_reference': args.prior_reference}
    if not Path(args.artifact_list).is_dir():
        input_paths['artifact_metadata'] = args.artifact_list
    output['inputs'] = {name: {'path': str(Path(path).resolve()), **file_info(path)} for name, path in input_paths.items()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ('artifacts', 'archives', 'artifact-list', 'workflow-run', 'jobs', 'logs', 'tested-metadata'):
        parser.add_argument('--' + flag, type=Path, required=True)
    parser.add_argument('--repo', type=Path, default=WORK.parent / 'vocab-ci-pending')
    parser.add_argument('--prior-evidence', type=Path, default=PRIOR_WORK / 'baseline-report/full-build-evidence.json')
    parser.add_argument('--prior-reference', type=Path,
                        default=PRIOR_WORK / 'verification/artifacts/ci-seed-reference-48479413586-1/reference.json')
    parser.add_argument('--run-id', type=int, required=True)
    parser.add_argument('--attempt', type=int, required=True)
    parser.add_argument('--tested-commit', required=True)
    parser.add_argument('--expected-head', required=True)
    parser.add_argument('--expected-tree', required=True)
    parser.add_argument('--expected-producer', required=True)
    parser.add_argument('--json-state-zip', type=Path)
    parser.add_argument('--catalog', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args(argv)
    checks = Checks()
    output = {'schema': 1, 'kind': 'independent-ci-pending-artifact-acceptance', 'status': 'FAIL',
              'requested_run': {'id': args.run_id, 'attempt': args.attempt,
                                'pr_head': args.expected_head, 'tested_merge': args.tested_commit},
              'verification_method': 'Independent standard-library proof, ZIP, metadata, snapshot and original log inspection; no candidate validation imports or new builds.',
              'unverified': []}
    code = 0
    try:
        verify(args, checks, output)
        output['status'] = 'PASS'
    except Missing as error:
        output.update(status='INCOMPLETE', error=str(error))
        code = 2
    except (Invalid, KeyError, AttributeError, IndexError, TypeError, ValueError, OSError,
            zipfile.BadZipFile, subprocess.SubprocessError) as error:
        output['error'] = f'{type(error).__name__}: {error}'
        code = 1
    output['checks'] = checks.count
    output['sections_passed'] = checks.sections
    if checks.failure_details:
        output['failure_details'] = checks.failure_details
    output['verifier'] = {'path': str(Path(__file__).resolve()), **file_info(Path(__file__))}
    encoded = json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding='utf-8')
    sys.stdout.write(encoded)
    return code


if __name__ == '__main__':
    raise SystemExit(main())

