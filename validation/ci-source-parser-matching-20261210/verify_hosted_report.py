"""Verify authenticated hosted report evidence; does not rerun builds or browsers."""
import argparse
import hashlib
import importlib.util
import json
import math
from pathlib import Path, PurePosixPath
import re
import stat
import sys
from types import SimpleNamespace
import zipfile

BROWSER_REPORTS = (
    'chinese-reference-layout.json', 'dictionary-navigation.json',
    'study-reliability.json', 'paged-browser-performance.json',
    'japanese-definitions.json', 'pitch-accent-browser.json',
    'jlpt-examples-browser.json', 'study-scheduling.json',
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def file_proof(path):
    path = Path(path)
    require(path.is_file() and not path.is_symlink(), 'not a regular evidence file: ' + str(path))
    return {'bytes': path.stat().st_size, 'sha256': sha(path)}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def exact(left, right):
    return canonical(left) == canonical(right)


def load(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, 'duplicate evidence JSON key: ' + key)
            result[key] = value
        return result
    def number(text):
        value = float(text)
        require(math.isfinite(value), 'non-finite evidence JSON number')
        return value
    def invalid(text):
        raise ValueError('non-finite evidence JSON constant: ' + text)
    return json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=unique,
                      parse_float=number, parse_constant=invalid)


def safe_path(name, *, directory=False):
    require(isinstance(name, str) and name and '\\' not in name and ':' not in name
            and '\x00' not in name, 'unsafe evidence path')
    normalized = name[:-1] if directory and name.endswith('/') else name
    path = PurePosixPath(normalized)
    require(normalized and not path.is_absolute()
            and all(part not in ('', '.', '..') for part in normalized.split('/'))
            and path.as_posix() == normalized, 'noncanonical evidence path')
    return path


def unpack(archive, output):
    output.mkdir(parents=True, exist_ok=False)
    with zipfile.ZipFile(archive) as z:
        infos, seen = z.infolist(), set()
        require(sum(info.file_size for info in infos) < 256 * 1024 * 1024,
                'report too large')
        for info in infos:
            path = safe_path(info.filename, directory=info.is_dir())
            key = path.as_posix()
            require(key not in seen, 'duplicate normalized ZIP destination')
            require(stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG, stat.S_IFDIR),
                    'ZIP link/nonregular member')
            seen.add(key)
        for info in infos:
            destination = output / safe_path(info.filename, directory=info.is_dir())
            if info.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
            else:
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(z.read(info))


def normalize_files(evidence):
    version = evidence['public_manifest']['version']
    require(isinstance(version, str) and re.fullmatch('[a-f0-9]{20}', version),
            'invalid catalog version')
    files = evidence['public_files']
    require(isinstance(files, dict) and 'manifest.json' in files, 'missing manifest proof')
    result = {}
    for name, proof in files.items():
        safe_path(name)
        require(isinstance(proof, dict) and set(proof) == {'bytes', 'sha256'}
                and type(proof['bytes']) is int and proof['bytes'] >= 0
                and isinstance(proof['sha256'], str)
                and re.fullmatch('[a-f0-9]{64}', proof['sha256']), 'invalid public file proof')
        if name == 'manifest.json':
            continue
        require(name.startswith(version + '/'), 'unexpected public body path')
        result[name.removeprefix(version + '/')] = proof
    require(result, 'empty public body inventory')
    return result


def bound_evidence(directory, report):
    documents = {}
    expected_names = {'scenario_evidence': 'full-build-scenarios.json',
                      'actual_and_normalized_evidence': 'full-build-evidence.json'}
    for key, filename in expected_names.items():
        pointer = report[key]
        require(pointer['file'] == filename, 'unexpected evidence pointer')
        require(sha(directory / filename) == pointer['sha256'], 'evidence file digest differs')
        documents[key] = load(directory / filename)
    scenarios = documents['scenario_evidence']
    names = {'baseline', 'candidate', 'db-seed', 'db-warm', 'db-partial',
             'json-seed', 'json-warm', 'json-missing', 'json-corrupt'}
    require(set(scenarios) == names, 'scenario set differs')
    digests = {name: hashlib.sha256(canonical(proof)).hexdigest()
               for name, proof in scenarios.items()}
    require(exact(digests, report['scenario_evidence']['digests']),
            'canonical proof binding differs')
    require(len({digests[name] for name in names - {'baseline'}}) == 1,
            'eight candidate complete proofs differ')
    require(exact(documents['actual_and_normalized_evidence'],
                  {name: scenarios[name] for name in ('baseline', 'candidate')}),
            'baseline/candidate evidence file differs from scenario evidence')
    return scenarios, digests


def validation_module(repo):
    sys.path[:0] = [str(repo), str(repo / 'benchmarks')]
    path = repo / 'benchmarks/data-build-performance.py'
    spec = importlib.util.spec_from_file_location('hosted_acceptance_build_checks', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def verify_scenarios(directory, report, scenarios, repo, execution_id):
    execution = report['execution']
    require(execution['id'] == execution_id, 'execution run/attempt/tested merge differs')
    require(type(execution['builds']) is int and execution['builds'] == 9
            and type(execution['candidate_independent_audits']) is int
            and execution['candidate_independent_audits'] == 8, 'missing full scenarios/audits')
    require(execution['same_runner_cold_pair'] is True
            and execution['topology'] == 'early-json-seed'
            and execution['cache_speedup_comparison'] is False, 'changed verification topology')
    expected_stages = {'cold', 'db-seed', 'seed', 'json-seed', 'json-snapshot',
                       'db-cache', 'json-warm', 'json-recovery'}
    require(set(execution['stage_inputs']) == expected_stages
            and all(isinstance(value, str) and re.fullmatch('[a-f0-9]{64}', value)
                    for value in execution['stage_inputs'].values()), 'invalid stage bindings')
    require(sha(directory / 'cold.json') == execution['stage_inputs']['cold'],
            'cold stage digest differs')
    cold = load(directory / 'cold.json')
    require(cold['schema'] == 3 and cold['kind'] == 'cold-pair'
            and set(cold['runs']) == {'baseline', 'candidate'}, 'invalid cold stage')
    context = cold['context']
    checks = validation_module(repo)
    checks.validate_context(SimpleNamespace(candidate=repo, execution_id=execution_id,
                           audit_workers=execution['audit_workers']), context, verify_inputs=False)
    require(exact(report['validation_context']['sources'], context['sources'])
            and report['validation_context']['source_lock_sha256'] == context['code']['frozen_lock']['sha256']
            and report['validation_context']['created'] == context['created']
            and report['validation_context']['kind'] == 'historical-regression'
            and report['baseline_commit'] == context['baseline_commit']
            and report['source_sha256'] == checks.SOURCE_SHA
            and report['examples_sha256'] == checks.EXAMPLES_SHA
            and report['python'] == context['runtime']['python'], 'report context differs')
    require(set(report['runs']) == {'baseline', 'candidate'}
            and set(report['layer_cache_scenarios']) == {'seed', 'warm', 'partial'}
            and set(report['export_cache_scenarios']) == {'seed', 'warm', 'missing', 'corrupt'},
            'scenario summary set differs')
    summaries = dict(report['runs'])
    summaries.update({'db-' + name: value for name, value in report['layer_cache_scenarios'].items()})
    summaries.update({'json-' + name: value for name, value in report['export_cache_scenarios'].items()})
    require(all('evidence' not in value for value in summaries.values()), 'unexpected embedded evidence')
    records = {name: {**summary, 'evidence': scenarios[name]} for name, summary in summaries.items()}
    require(exact({name: records[name] for name in ('baseline', 'candidate')}, cold['runs']),
            'cold scenario summaries/evidence differ from bound cold stage')
    candidate, _ = checks.verify_pair(records, context)
    for name in checks.SCENARIOS[2:]:
        checks.verify_result(name, records[name], candidate, context)
    require(len({records[name]['export_cache_key'] for name in checks.JSON_SCENARIOS}) == 1,
            'JSON scenarios use different cache identities')
    require(report['export_cache_expected_evidence_sha256'] == checks.evidence_digest(candidate),
            'JSON reference digest differs')
    for key in ('paging_verification', 'japanese_verification',
                'japanese_learning_verification', 'pitch_accent_verification'):
        require(exact(report[key], candidate[key]), 'aggregate optional proof differs: ' + key)
    return context, records


def observations(value):
    booleans, errors = {}, {}
    def walk(item, path=()):
        if type(item) is bool:
            booleans['/'.join(path)] = item
        elif isinstance(item, dict):
            for key, child in item.items():
                if key == 'pageErrors':
                    errors['/'.join(path + (key,))] = child
                walk(child, path + (key,))
        elif isinstance(item, list):
            for index, child in enumerate(item):
                walk(child, path + (str(index),))
    walk(value)
    return booleans, errors


def verify_browser_reports(directory, previous, candidate, records):
    result, error_arrays = {}, 0
    for name in BROWSER_REPORTS:
        current, old = load(directory / name), load(previous / name)
        require(isinstance(current, dict) and set(current) == set(old),
                'browser report schema differs: ' + name)
        booleans, errors = observations(current)
        old_booleans, old_errors = observations(old)
        # Preserve deliberate false observations (e.g. synthetic event trust or
        # an absent UI candidate). A generic all-booleans-true check is wrong.
        require(exact(booleans, old_booleans), 'browser Boolean assertions differ: ' + name)
        require(set(errors) == set(old_errors) and all(value == [] for value in errors.values()),
                'missing/nonempty browser page error observations: ' + name)
        error_arrays += len(errors)
        if 'checks' in current:
            require(type(current['checks']) is type(old['checks']) and current['checks'],
                    'missing browser checks: ' + name)
            if name != 'study-reliability.json':
                require(exact(current['checks'], old['checks']), 'browser named checks differ: ' + name)
            else:
                require(len(current['checks']) == len(old['checks']) == 4,
                        'study reliability case coverage differs')
                for row in current['checks'][:2]:
                    require(row['entry'] == 1580400 and row['reading'] in ('うわて', 'かみて'),
                            'study entry/reading case differs')
                require(current['checks'][2]['duplicate_cards_added'] == 0
                        and current['checks'][3]['total_cards'] == 3
                        and current['checks'][3]['total_reviews'] == 3, 'study counts differ')
        if 'catalog' in current:
            cat = current['catalog']
            manifest = candidate['public_manifest']
            require(cat['version'] == manifest['version'] and cat['snapshot'] == manifest['snapshot'],
                    'browser catalog differs from candidate: ' + name)
            for key, value in cat.items():
                if key in manifest:
                    require(exact(value, manifest[key]), 'browser catalog field differs: ' + key)
        if name == 'paged-browser-performance.json':
            require([row['name'] for row in current['results']] == [row['name'] for row in old['results']],
                    'paged browser case coverage differs')
            for row, old_row in zip(current['results'], old['results']):
                require(exact(row['evidence'], old_row['evidence']), 'paged content evidence differs')
            require(exact(current['catalog']['manifest'], candidate['public_files']['manifest.json'])
                    and current['catalog']['files'] == len(candidate['public_files']),
                    'paged browser manifest/inventory scope differs')
        if name == 'study-scheduling.json':
            rows = current['measurements']
            require([row['cards'] for row in rows] == [250, 1000, 2000]
                    and all(row['schedulesAndDueOrderEqual'] is True
                            and len(row['samples']) == 5 for row in rows), 'scheduler cases differ')
        result[name] = {**file_proof(directory / name), 'boolean_observations': len(booleans),
                        'page_error_arrays': len(errors)}
    require(error_arrays == 13, 'expected thirteen explicit browser page error arrays')
    for name in ('browser-catalog.json', 'quality-catalog.json'):
        require(exact(load(directory / name), records['candidate']['public_summary']),
                'verified consumer catalog differs from candidate: ' + name)
    return result, error_arrays


def verify(args):
    args.repo_root = args.repo_root.resolve()
    metadata = load(args.metadata)
    require(metadata['name'] == 'production-build-comparison', 'wrong report artifact name')
    require(args.archive.stat().st_size == metadata['size_in_bytes'], 'ZIP size mismatch')
    archive_sha = sha(args.archive)
    require(metadata['digest'] == 'sha256:' + archive_sha, 'ZIP GitHub digest mismatch')
    require(metadata['workflow_run']['id'] == args.run_id, 'wrong workflow artifact')
    require(metadata['workflow_run']['head_sha'] == args.head, 'wrong head artifact')
    require(type(args.run_attempt) is int and args.run_attempt > 0
            and re.fullmatch('[a-f0-9]{40}', args.tested_merge), 'invalid exact execution identity')
    unpack(args.archive, args.output)
    report = load(args.output / 'full-build.json')
    require(report['equivalent'] is True and report['different'] == [], 'builds differ')
    scenarios, digests = bound_evidence(args.output, report)
    execution_id = f'{args.run_id}-{args.run_attempt}-{args.tested_merge}'
    context, records = verify_scenarios(args.output, report, scenarios, args.repo_root, execution_id)
    previous_report = load(args.previous / 'full-build.json')
    previous_scenarios, previous_digests = bound_evidence(args.previous, previous_report)
    candidate, prior = scenarios['candidate'], previous_scenarios['candidate']
    current_files, old_files = normalize_files(candidate), normalize_files(prior)
    require(exact(current_files, old_files), 'public body file SHA/byte inventory changed')
    current_manifest = {k: v for k, v in candidate['public_manifest'].items() if k != 'version'}
    previous_manifest = {k: v for k, v in prior['public_manifest'].items() if k != 'version'}
    require(exact(current_manifest, previous_manifest), 'manifest content changed beyond version')
    database_keys = ('master', 'examples', 'chinese_sidecar', 'chinese_sidecar_normalized',
                     'master_counts', 'example_counts', 'translation_statuses', 'note_statuses')
    for key in database_keys:
        require(exact(candidate[key], prior[key]), 'database/content evidence changed: ' + key)
    japanese_keys = ('counts', 'core_entries_checked', 'source_records_checked',
                     'source_records_sha256', 'credits_sha256', 'editorial_registry',
                     'raw_source_provenance', 'raw_source_provenance_sha256')
    for key in japanese_keys:
        require(exact(candidate['japanese_verification'][key], prior['japanese_verification'][key]),
                'Japanese source evidence changed: ' + key)
    browser_reports, page_errors = verify_browser_reports(args.output, args.previous, candidate, records)
    result = {
        'schema': 2, 'status': 'PASS', 'run_id': args.run_id, 'run_attempt': args.run_attempt,
        'head_sha': args.head, 'tested_merge_sha': args.tested_merge,
        'artifact_id': metadata['id'], 'artifact_name': metadata['name'],
        'archive': {'bytes': args.archive.stat().st_size, 'sha256': archive_sha},
        'metadata_file': file_proof(args.metadata), 'verifier': file_proof(__file__),
        'report_file': file_proof(args.output / 'full-build.json'),
        'execution': report['execution'], 'context': context,
        'scenario_proof_sha256': digests, 'validated_scenarios': list(records),
        'validated_candidate_independent_audits': 8,
        'scenario_summaries': {name: {'subprocess_wall_seconds': record['subprocess_wall_seconds'],
                                     'audit_stage_count': len(record['audit_seconds']),
                                     'layer_reuse': record['layer_reuse'],
                                     'export_cache_reuse': record['export_cache_reuse']}
                               for name, record in records.items()},
        'previous_report': {'execution_id': previous_report['execution']['id'],
                            'report_file': file_proof(args.previous / 'full-build.json'),
                            'scenario_file': file_proof(args.previous / 'full-build-scenarios.json'),
                            'candidate_proof_sha256': previous_digests['candidate']},
        'previous_version': prior['public_manifest']['version'],
        'new_version': candidate['public_manifest']['version'],
        'unchanged_public_body_files': len(current_files),
        'unchanged_public_body_bytes': sum(v['bytes'] for v in current_files.values()),
        'manifest_fields_allowed_to_change': ['version'],
        'manifest_fields_changed': [] if candidate['public_manifest']['version'] == prior['public_manifest']['version'] else ['version'],
        'equal_database_evidence_fields': list(database_keys),
        'equal_japanese_proof_fields': list(japanese_keys),
        'browser_reports': browser_reports, 'page_error_arrays_checked': page_errors,
        'scope': ('Verified report ZIP against supplied GitHub artifact metadata; bound exact run/attempt/tested merge, '
                  'cold stage and checkout input hashes; revalidated nine result/proof records including eight independent-audit '
                  'stage/profile declarations and cache transitions using the repository gate; compared full public-body SHA/byte '
                  'inventories with digest-bound previously accepted evidence and checked eight browser/Node report schemas and assertions. '
                  'No source builds, source audits or browsers were rerun. Large catalog bodies and DB/JSON state archives were not downloaded '
                  'by this verifier; intermediate stage-parent payloads other than cold.json were not independently reopened here. '
                  'GitHub run/job success, PR merge identity, freshness and Pages deployment require separate verification.'),
    }
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    args.receipt.write_text(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: result[key] for key in ('status', 'run_id', 'run_attempt', 'artifact_id',
                     'validated_scenarios', 'unchanged_public_body_files', 'unchanged_public_body_bytes',
                     'page_error_arrays_checked')}, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('archive', 'metadata', 'output', 'previous', 'receipt', 'repo-root'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--run-id', type=int, required=True)
    parser.add_argument('--run-attempt', type=int, required=True)
    parser.add_argument('--head', required=True)
    parser.add_argument('--tested-merge', required=True)
    verify(parser.parse_args())
