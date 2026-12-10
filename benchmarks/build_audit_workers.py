"""Bounded, read-only audits of one already sealed production catalog.

The worker entry point is an importable module so spawn never inherits SQLite
connections or partially populated validator globals from the build process.
Each invocation creates its own proof; no result survives an audit group.
"""
from concurrent.futures import ProcessPoolExecutor
import multiprocessing
from pathlib import Path
import sys
import time


def audit_job(job):
    name, root, repo, manifest, files, source_dir = job
    root, repo = Path(root), Path(repo)
    sys.path.insert(0, str(repo.resolve()))
    started = time.perf_counter()
    if name == 'japanese_catalog':
        from japanese_catalog_audit import audit
        proof = audit(root, manifest, files, Path(source_dir))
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
    return name, proof, round(time.perf_counter() - started, 3)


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


def optional_layer_audits(root, repo, manifest, files, source_dir, workers=2):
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
    if [name for name, _, _ in results] != names:
        raise ValueError('independent audit result scope changed')
    evidence, seconds = {}, {}
    for name, proof, elapsed in results:
        seconds[name] = elapsed
        if name != 'japanese_learning' or proof['file_count']:
            key = {'japanese_catalog': 'japanese_verification',
                   'japanese_learning': 'japanese_learning_verification',
                   'pitch_accent': 'pitch_accent_verification'}[name]
            evidence[key] = proof
    groups = ({'optional_layers': {'stages': names, 'workers': min(workers, len(names)),
                                   'wall_seconds': wall}} if names else {})
    return evidence, seconds, groups
