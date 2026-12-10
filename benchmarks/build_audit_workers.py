"""Bounded, read-only audits of one already sealed production catalog.

The worker entry point is an importable module so spawn never inherits SQLite
connections or partially populated validator globals from the build process.
Each invocation creates its own proof; no result survives an audit group.
"""
from concurrent.futures import ProcessPoolExecutor
import math
import multiprocessing
from pathlib import Path
import sys
import time


# The CLI coordinator validates stage results without loading source/audit
# modules. Keep this diagnostic wire contract independent of their import paths.
PROFILE_PHASES = (
    'input_file_proof', 'structural_validation', 'source_loading', 'source_index',
    'editorial_loading', 'sidecar_reads', 'core_reads', 'core_reconstruction',
    'provenance', 'orchestration',
)
PROFILE_COUNTERS = (
    'core_entries', 'core_senses', 'source_records', 'core_files_read',
    'japanese_buckets', 'source_pos_computations', 'source_english_computations',
    'target_projection_computations', 'target_english_computations',
)


def validate_japanese_profile(profile, elapsed, proof, files=None, version=None):
    """Check diagnostic accounting without granting it content authority."""
    def require(condition, message):
        if not condition:
            raise ValueError('invalid Japanese audit profile: ' + message)

    require(isinstance(profile, dict)
            and set(profile) == {'schema', 'phases_seconds', 'counters', 'total_seconds'}
            and type(profile['schema']) is int and profile['schema'] == 1, 'schema')
    phases, counters = profile['phases_seconds'], profile['counters']
    require(isinstance(phases, dict) and set(phases) == set(PROFILE_PHASES), 'phase scope')
    require(isinstance(counters, dict) and set(counters) == set(PROFILE_COUNTERS), 'counter scope')
    values = [*phases.values(), profile['total_seconds']]
    require(all(type(value) in (int, float) and math.isfinite(value) and value >= 0
                for value in values), 'finite non-negative seconds')
    require(abs(sum(phases.values()) - profile['total_seconds']) <= 0.000001,
            'subphases do not account for total time')
    require(type(elapsed) in (int, float) and math.isfinite(elapsed)
            and profile['total_seconds'] <= elapsed + 0.005, 'profile exceeds worker wall')
    require(all(type(value) is int and value >= 0 for value in counters.values()), 'counter types')
    require(counters['core_entries'] == proof.get('core_entries_checked', 0)
            and counters['source_records'] == proof.get('source_records_checked', 0),
            'counts differ from independently verified proof')
    require(counters['source_english_computations'] <= counters['source_pos_computations']
            <= counters['source_records'], 'source cache is not bounded by this audit')
    require(counters['target_projection_computations'] <= counters['core_senses']
            and counters['target_english_computations'] <= counters['core_senses'],
            'target computations exceed visited senses')
    require(counters['japanese_buckets'] == (256 if proof['file_count'] else 0), 'bucket coverage')
    if files is not None:
        require(isinstance(version, str), 'missing version for core file counts')
        expected = sum(path.startswith(version + '/entries/') for path in files) if proof['file_count'] else 0
        require(counters['core_files_read'] == expected, 'core file coverage')


def audit_job(job):
    name, root, repo, manifest, files, source_dir = job
    root, repo = Path(root), Path(repo)
    sys.path.insert(0, str(repo.resolve()))
    started = time.perf_counter()
    profile = {}
    if name == 'japanese_catalog':
        from japanese_catalog_audit import audit
        proof = audit(root, manifest, files, Path(source_dir), profile=profile)
    elif name == 'japanese_learning':
        from japanese_learning_audit import audit
        proof = audit(root, manifest, files,
                      registry_path=repo / 'scripts/japanese-learning.json',
                      editorial_path=repo / 'scripts/japanese-supplements.json')
    elif name == 'pitch_accent':
        from pitch_accent_audit import audit
        proof = audit(root, manifest, files,
                      source_path=repo / 'scripts/pitch-accent-source.json',
                      excerpt_path=repo / 'scripts/pitch-accent-unidic.json')
    else:
        raise ValueError('unknown independent audit: ' + str(name))
    elapsed = round(time.perf_counter() - started, 3)
    if name == 'japanese_catalog':
        validate_japanese_profile(profile, elapsed, proof, files, manifest['version'])
    return name, proof, elapsed, profile


def run_jobs(jobs, workers, *, runner=audit_job):
    """Return complete results and the one non-overlapping group wall time."""
    if type(workers) is not int or workers not in (1, 2):
        raise ValueError('audit workers must be 1 or 2')
    if not jobs:
        return [], 0.0
    started = time.perf_counter()
    if workers == 1 or len(jobs) == 1:
        results = [runner(job) for job in jobs]
    else:
        with ProcessPoolExecutor(max_workers=workers,
                                 mp_context=multiprocessing.get_context('spawn')) as pool:
            futures = [pool.submit(runner, job) for job in jobs]
            # Consume every submitted result. Exceptions remain fatal and no
            # partially successful group is returned to the caller.
            results, failure = [], None
            for future in futures:
                try:
                    results.append(future.result())
                except Exception as error:
                    if failure is None:
                        failure = error
            if failure is not None:
                raise failure
    return results, round(time.perf_counter() - started, 3)


def optional_layer_audits(root, repo, manifest, files, source_dir, workers=2, *, profiles=None):
    if profiles is not None and (not isinstance(profiles, dict) or profiles):
        raise ValueError('audit profiles must start as an empty dictionary')
    names = []
    if manifest.get('japaneseIndex') == 1:
        if source_dir is None:
            raise ValueError('Japanese source proof required')
        names.extend(('japanese_catalog', 'japanese_learning'))
    if manifest.get('pitchAccent') == 1:
        names.append('pitch_accent')
    jobs = [(name, str(root), str(repo), manifest, files,
             str(source_dir) if source_dir is not None else None) for name in names]
    results, wall = run_jobs(jobs, workers)
    if [name for name, _, _, _ in results] != names:
        raise ValueError('independent audit result scope changed')
    evidence, seconds, measured = {}, {}, {}
    for name, proof, elapsed, profile in results:
        seconds[name] = elapsed
        if name == 'japanese_catalog':
            if not isinstance(profile, dict) or not profile:
                raise ValueError('missing Japanese audit profile')
            measured[name] = profile
        elif profile:
            raise ValueError('unexpected independent audit profile: ' + name)
        if name != 'japanese_learning' or proof['file_count']:
            key = {'japanese_catalog': 'japanese_verification',
                   'japanese_learning': 'japanese_learning_verification',
                   'pitch_accent': 'pitch_accent_verification'}[name]
            evidence[key] = proof
    groups = ({'optional_layers': {'stages': names, 'workers': min(workers, len(names)),
                                   'wall_seconds': wall}} if names else {})
    # Diagnostic intervals never enter deterministic proof objects. Publish
    # them only after every worker and result-scope check has succeeded.
    if profiles is not None:
        profiles.update(measured)
    return evidence, seconds, groups
