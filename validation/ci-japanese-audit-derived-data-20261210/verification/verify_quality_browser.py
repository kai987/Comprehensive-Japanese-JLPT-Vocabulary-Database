"""Independent artifact/log inspection. Never builds or calls GitHub APIs."""
import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat
import zipfile

REPORTS = ['chinese-reference-layout', 'dictionary-navigation', 'study-reliability',
           'paged-browser-performance', 'japanese-definitions', 'pitch-accent-browser',
           'jlpt-examples-browser', 'study-scheduling']
QUALITY_STEPS = [
    'Evaluate fixed Japanese matching cases on the sealed candidate',
    'Screen original and revised Chinese glosses',
    'Audit missing senses and generate next translation batch',
    'Measure exact sense example coverage on the sealed candidate',
]
DEPENDENCIES = {
    'route': [], 'cold': ['route'], 'db-seed': ['route'],
    'seed': ['route', 'cold', 'db-seed'], 'quality': ['route', 'cold'],
    'db-cache': ['route', 'seed'], 'json-seed': ['route', 'db-seed'],
    'json-cache (json-warm)': ['route', 'seed', 'json-seed'],
    'json-cache (json-recovery)': ['route', 'seed', 'json-seed'],
    'assemble': ['route', 'seed', 'db-cache', 'json-seed',
                 'json-cache (json-warm)', 'json-cache (json-recovery)'],
    'browser': ['route', 'cold'],
    'full-source': ['route', 'cold', 'db-seed', 'seed', 'quality', 'db-cache', 'json-seed',
                    'json-cache (json-warm)', 'json-cache (json-recovery)', 'assemble', 'browser'],
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(Path(path).read_text())


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'),
                      ensure_ascii=False, allow_nan=False).encode('utf-8')


def proof(path):
    data = Path(path).read_bytes()
    return {'path': str(path), 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}


def stamp(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def clean_log(path):
    ansi = re.compile(r'\x1b\[[0-?]*[ -/]*[@-~]')
    return '\n'.join(ansi.sub('', re.sub(r'^\d{4}-\d{2}-\d{2}T\S+Z ', '', line))
                     for line in Path(path).read_text().splitlines())


def log_objects(text):
    decoder = json.JSONDecoder()
    objects, end = [], 0
    for match in re.finditer(r'(?m)^\s*\{', text):
        start = text.index('{', match.start())
        if start < end:
            continue
        try:
            value, finish = decoder.raw_decode(text, start)
        except (ValueError, json.JSONDecodeError):
            continue
        if isinstance(value, dict):
            objects.append(value)
            end = finish
    return objects


def matching_log(value, objects, label):
    expected = canonical(value)
    count = sum(canonical(candidate) == expected for candidate in objects)
    require(count == 1, f'{label}: expected one exact matching log JSON, got {count}')


def bind_run_jobs(run, raw_jobs, run_id, attempt, head):
    require(run['id'] == run_id and run['run_attempt'] == attempt
            and run['head_sha'] == head, 'unexpected run identity/attempt/head')
    jobs = raw_jobs['jobs']
    require(raw_jobs['total_count'] == len(jobs), 'incomplete job metadata pagination')
    require(len({j['name'] for j in jobs}) == len(jobs), 'duplicate job name')
    require(all(j['run_id'] == run_id and j['run_attempt'] == attempt
                and j['head_sha'] == head for j in jobs), 'job identity/attempt/head differs')
    return jobs


def artifact(directory, run, name):
    folder = directory / name
    meta = read(directory / (name + '.metadata.json'))
    archive = directory / (name + '.zip')
    require(meta['name'] == name and meta['expired'] is False, 'artifact name/expiration differs')
    require(meta['workflow_run']['id'] == run['id'] and meta['workflow_run']['head_sha'] == run['head_sha'],
            'artifact run/head identity differs')
    p = proof(archive)
    require(meta['size_in_bytes'] == p['bytes'] and meta['digest'] == 'sha256:' + p['sha256'],
            'artifact raw ZIP digest or size differs')
    with zipfile.ZipFile(archive) as zipped:
        require(zipped.testzip() is None, 'artifact ZIP CRC failure')
        members = zipped.infolist()
        require(len({m.filename for m in members}) == len(members), 'duplicate artifact ZIP members')
        expected = set()
        for m in members:
            path = PurePosixPath(m.filename)
            require(not path.is_absolute() and '..' not in path.parts, 'unsafe artifact member')
            if m.is_dir():
                continue
            expected.add(m.filename)
            local = folder / m.filename
            require(local.is_file() and not local.is_symlink(), 'missing/unsafe extracted file')
            require(stat.S_IFMT(m.external_attr >> 16) in (0, stat.S_IFREG), 'nonregular ZIP member')
            require(zipped.read(m) == local.read_bytes(), 'extracted file differs from original ZIP')
        require({p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file()} == expected,
                'extracted artifact contains unlisted files')
    return folder, {'id': meta['id'], 'name': name, 'zip': p, 'files': len(expected)}


def errors(value, where=''):
    found = []
    if isinstance(value, dict):
        for key, item in value.items():
            child = where + '/' + key
            if key == 'pageErrors':
                require(item == [], 'nonempty pageErrors at ' + child)
                found.append(child)
            found += errors(item, child)
    elif isinstance(value, list):
        for i, item in enumerate(value):
            found += errors(item, where + '/' + str(i))
    return found


def job_rows(jobs):
    result = []
    for job in jobs:
        seconds = None
        if job['conclusion'] != 'skipped' and job.get('completed_at'):
            seconds = (stamp(job['completed_at']) - stamp(job['started_at'])).total_seconds()
            require(seconds >= 0, 'executed job has inverted timestamps')
        result.append({'name': job['name'], 'id': job['id'], 'conclusion': job['conclusion'],
                       'started_at': job['started_at'], 'completed_at': job['completed_at'],
                       'executed_job_wall_seconds': seconds})
    return result


def hardware(artifact_dir):
    records = {}
    for path in sorted(artifact_dir.glob('*/**/hardware.txt')):
        fields = dict(line.split(':', 1) for line in path.read_text().splitlines() if ':' in line)
        records[path.relative_to(artifact_dir).as_posix()] = {
            key: fields[key].strip() for key in ('Architecture', 'CPU(s)', 'Model name',
                                                'Thread(s) per core', 'Core(s) per socket') if key in fields}
    return records


def verify(args):
    run, raw_jobs = read(args.run), read(args.jobs)
    jobs = bind_run_jobs(run, raw_jobs, args.run_id, args.attempt, args.head)
    prior_run = read(args.prior_run)
    prior_jobs = bind_run_jobs(prior_run, read(args.prior_jobs), args.prior_run_id,
                               args.prior_attempt, args.prior_head)
    require(prior_run['status'] == 'completed' and prior_run['conclusion'] == 'success'
            and {j['name'] for j in prior_jobs} == set(DEPENDENCIES)
            and all(j['status'] == 'completed' and j['conclusion'] == 'success' for j in prior_jobs),
            'prior timing baseline is not a complete successful full workflow')
    prior_suffix = str(prior_run['id']) + '-' + str(prior_run['run_attempt'])
    prior_quality, prior_qa = artifact(args.prior_quality.parent, prior_run,
                                        'ci-quality-diagnostics-' + prior_suffix)
    prior_browser, prior_ba = artifact(args.prior_browser.parent, prior_run,
                                        'ci-browser-diagnostics-' + prior_suffix)
    require(prior_quality.resolve() == args.prior_quality.resolve()
            and prior_browser.resolve() == args.prior_browser.resolve(), 'prior artifact paths differ')
    by_name = {j['name']: j for j in jobs}
    for name in ('quality', 'browser'):
        require(by_name[name]['status'] == 'completed' and by_name[name]['conclusion'] == 'success', name + ' did not succeed')
    result = {'schema': 1, 'kind': 'independent-quality-browser-acceptance', 'run_id': run['id'],
              'run_attempt': run['run_attempt'], 'head_sha': run['head_sha'],
              'workflow_status_at_inspection': run['status'], 'workflow_conclusion_at_inspection': run['conclusion'],
              'metadata': {'run': proof(args.run), 'jobs': proof(args.jobs)}, 'job_times': job_rows(jobs),
              'verifier': proof(Path(__file__))}
    suffix = str(run['id']) + '-' + str(run['run_attempt'])
    quality, qa = artifact(args.artifacts, run, 'ci-quality-diagnostics-' + suffix)
    browser, ba = artifact(args.artifacts, run, 'ci-browser-diagnostics-' + suffix)
    result['artifact_checks'] = [qa, ba]
    qtext, btext = clean_log(args.quality_log), clean_log(args.browser_log)
    qobjects, bobjects = log_objects(qtext), log_objects(btext)
    result['logs'] = {'quality': proof(args.quality_log), 'browser': proof(args.browser_log)}
    qsteps = {step['name']: step for step in by_name['quality']['steps']}
    for name in QUALITY_STEPS:
        require(qsteps[name]['conclusion'] == 'success', 'quality check not successful: ' + name)
    reports = {name: read(quality / name) for name in (
        'japanese-review-evaluation.json', 'chinese-source-screening.json',
        'chinese-translation-queue.json', 'sense-example-coverage.json')}
    ja = reports['japanese-review-evaluation.json']
    require(ja['contractPassed'] is True and ja['humanGoldCases'] == 0, 'Japanese contract/human gold threshold failed')
    require(ja['strata']['synthetic_contract']['cases'] >= 20 and ja['strata']['ai_assessed_public']['cases'] >= 15,
            'Japanese fixed evaluation scope too small')
    require(all(v['forcedAssignments'] == 0 for v in ja['strata'].values()), 'Japanese forced assignment present')
    counts = Counter(case['stratum'] for case in ja['cases'])
    require(all(counts[k] == v['cases'] for k, v in ja['strata'].items()), 'Japanese per-case stratum counts differ')
    require(all(case['contractPassed'] for case in ja['cases'] if case['stratum'] == 'synthetic_contract'),
            'Japanese synthetic case contract failed')
    matching_log({k: v for k, v in ja.items() if k != 'cases'}, qobjects, 'Japanese evaluation')
    matching_log(reports['chinese-source-screening.json'], qobjects, 'Chinese screening')
    matching_log({k: v for k, v in reports['chinese-translation-queue.json'].items() if k != 'queue'},
                 qobjects, 'Chinese queue')
    require('python -m scripts.example_coverage ' in qtext, 'coverage command absent from log')
    require('Example coverage failed:' not in qtext and '##[error]' not in qtext, 'quality error marker exists')
    catalog = read(quality / 'quality-catalog.json')
    require(canonical(catalog) == canonical(read(browser / 'browser-catalog.json')),
            'quality/browser restored different catalogs')
    coverage = reports['sense-example-coverage.json']
    for field in ('version', 'snapshot'):
        require(coverage[field] == catalog[field], 'coverage catalog identity differs')
    require(coverage['counts']['all']['entries'] == catalog['entries'], 'coverage entry count differs')
    quality_report = {}
    for name, value in reports.items():
        prior = prior_quality / name
        require(prior.is_file(), 'missing prior quality report: ' + name)
        equal = canonical(value) == canonical(read(prior))
        require(equal, 'quality report differs from accepted baseline: ' + name)
        quality_report[name] = {'file': proof(quality / name),
                                'prior_file': proof(prior), 'exact_prior_report_equal': equal,
                                'comparison': 'canonical JSON bytes; bool/int/float remain distinct'}
    result['quality'] = {'checks': quality_report, 'catalog': catalog,
                         'japanese_strata': ja['strata'], 'chinese_source': reports['chinese-source-screening.json'],
                         'translation_queue_selected': reports['chinese-translation-queue.json']['selected'],
                         'coverage_counts': coverage['counts'],
                         'coverage_log_scope': 'The CLI writes its aggregate report to --output without echoing JSON; successful step plus original artifact bytes verified.'}
    bsteps = {step['name']: step for step in by_name['browser']['steps']}
    require(bsteps['Verify Chinese reference and original translation positions on real data']['conclusion'] == 'success',
            'browser command group failed')
    checked, error_paths, prior_error_paths = [], [], []
    for name in REPORTS:
        require('benchmarks/' + name + '.mjs' in btext, 'missing browser/learning command: ' + name)
        path = browser / (name + '.json')
        report = read(path)
        matching_log(report, bobjects, name)
        error_paths += errors(report, name)
        prior_error_paths += errors(read(prior_browser / (name + '.json')), name)
        require(not (browser / (name + '-failure.json')).exists(), 'failure report exists: ' + name)
        if 'catalog' in report:
            for field in ('version', 'snapshot'):
                if field in report['catalog']:
                    require(report['catalog'][field] == catalog[field], name + ': catalog binding differs')
        checked.append({'name': name, 'file': proof(path), 'log_json_matches': 1,
                        'scope': report.get('scope', report.get('dataScope'))})
    require(len(error_paths) == 13, 'unexpected browser pageErrors coverage')
    require(sorted(error_paths) == sorted(prior_error_paths), 'browser pageErrors coverage changed')
    schedule = read(browser / 'study-scheduling.json')
    require(len(schedule['measurements']) == 3 and all(m['schedulesAndDueOrderEqual'] is True for m in schedule['measurements']),
            'Node scheduling equivalence incomplete')
    require('##[error]' not in btext, 'browser log has Actions error marker')
    pngs = sorted(browser.glob('*.png'))
    require(len(pngs) == 39, 'unexpected screenshot coverage')
    prior_pngs = {path.name: path for path in prior_browser.glob('*.png')}
    require({path.name for path in pngs} == set(prior_pngs), 'screenshot filename coverage changed')
    from PIL import Image
    screenshots = []
    for png in pngs:
        with Image.open(png) as im:
            require(im.format == 'PNG', 'unexpected screenshot format')
            dimensions = im.size
            im.verify()
        prior_png = prior_pngs[png.name]
        with Image.open(prior_png) as im:
            require(im.format == 'PNG' and im.size == dimensions,
                    'screenshot dimensions differ: ' + png.name)
            im.verify()
        screenshots.append({'name': png.name, 'width': dimensions[0], 'height': dimensions[1],
                            'file': proof(png), 'prior_file': proof(prior_png)})
    result['browser'] = {'checks': checked, 'chromium_checks': 7, 'node_checks': 1,
                         'empty_page_error_arrays': error_paths, 'valid_png_files': len(pngs),
                         'prior_page_error_coverage_equal': True,
                         'prior_screenshot_names_and_dimensions_equal': True,
                         'screenshots': screenshots,
                         'screenshot_comparison_scope': 'PNG integrity, names and dimensions checked; '
                             'pixel bytes are recorded but cross-runner pixel equality is not required.'}
    result['hardware'] = hardware(args.artifacts)
    prior_end = max(stamp(job['completed_at']) for job in prior_jobs)
    prior_elapsed = (prior_end - stamp(prior_run['run_started_at'])).total_seconds()
    require(prior_elapsed > 0, 'prior timing baseline has invalid elapsed time')
    result['previous_run_evidence'] = {'run_id': prior_run['id'], 'run_attempt': prior_run['run_attempt'],
                                       'head_sha': prior_run['head_sha'],
                                       'run': proof(args.prior_run), 'jobs': proof(args.prior_jobs),
                                       'artifact_checks': [prior_qa, prior_ba],
                                       'elapsed_seconds': prior_elapsed,
                                       'hardware': hardware(args.prior_quality.parent)}
    if run['status'] == 'completed':
        require(run['conclusion'] == 'success', 'workflow failed despite quality/browser success')
        require(set(by_name) == set(DEPENDENCIES) and all(j['conclusion'] == 'success' for j in jobs),
                'full workflow job set/success incomplete')
        end = max(stamp(j['completed_at']) for j in jobs)
        start = stamp(run['run_started_at'])
        first = min(stamp(j['started_at']) for j in jobs)
        elapsed = (end - start).total_seconds()
        chain, current = [], 'full-source'
        while True:
            chain.append(current)
            parents = DEPENDENCIES[current]
            if not parents:
                break
            current = max(parents, key=lambda name: stamp(by_name[name]['completed_at']))
        chain.reverse()
        critical = []
        previous = start
        for name in chain:
            j = by_name[name]
            began, completed = stamp(j['started_at']), stamp(j['completed_at'])
            critical.append({'name': name, 'wait_from_limiting_predecessor_seconds': (began - previous).total_seconds(),
                             'job_seconds': (completed - began).total_seconds()})
            previous = completed
        require(sum(r['wait_from_limiting_predecessor_seconds'] + r['job_seconds'] for r in critical) == elapsed,
                'critical path intervals do not reconstruct workflow elapsed')
        result['timing'] = {'run_started_at': run['run_started_at'], 'run_updated_at': run['updated_at'],
                            'run_updated_elapsed_seconds': (stamp(run['updated_at']) - start).total_seconds(),
                            'last_job_completed_at': end.isoformat(),
                            'workflow_elapsed_seconds': elapsed, 'runner_window_seconds': (end - first).total_seconds(),
                            'cumulative_executed_job_seconds': sum(r['executed_job_wall_seconds'] for r in result['job_times']),
                            'observed_limiting_dependency_chain': critical,
                            'previous_run': prior_run['id'], 'previous_run_attempt': prior_run['run_attempt'],
                            'previous_elapsed_seconds': prior_elapsed,
                            'observed_reduction_seconds': prior_elapsed - elapsed,
                            'observed_reduction_percent': (prior_elapsed - elapsed) / prior_elapsed * 100,
                            'scope': 'Different hosted runners and source/cache/network conditions; observed elapsed difference, not causal code-only speedup. Cumulative job wall is not workflow elapsed or billed minutes.'}
        result['status'] = 'PASS'
    else:
        result['status'] = 'QUALITY_BROWSER_PASS_WORKFLOW_PENDING'
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('run', 'jobs', 'artifacts', 'quality-log', 'browser-log', 'prior-quality',
                 'prior-browser', 'prior-run', 'prior-jobs', 'output'):
        p.add_argument('--' + name, type=Path, required=True)
    p.add_argument('--run-id', required=True, type=int)
    p.add_argument('--head', required=True)
    p.add_argument('--attempt', required=True, type=int)
    p.add_argument('--prior-run-id', required=True, type=int)
    p.add_argument('--prior-head', required=True)
    p.add_argument('--prior-attempt', required=True, type=int)
    args = p.parse_args()
    try:
        result = verify(args)
    except Exception as error:
        result = {'status': 'FAIL', 'error': str(error), 'exception': type(error).__name__}
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
        raise
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'status': result['status'], 'run': result['run_id'], 'attempt': result['run_attempt'],
                      'quality_reports': len(result['quality']['checks']),
                      'browser_learning_reports': len(result['browser']['checks']),
                      'timing': result.get('timing')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
