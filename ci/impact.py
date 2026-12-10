"""Choose verification work from the complete PR diff, with a closed allowlist.

An unknown path, an unreadable diff, or a non-PR invocation requires the full
data comparison. A UI route still requires the complete verified catalog and
real-data browser checks; the workflow falls back to full when reuse misses.
"""

import argparse
import json
from pathlib import Path, PurePosixPath
import re
import subprocess

SHA = re.compile(r'[0-9a-f]{40}')
UI_FILES = {
    'web/package.json', 'web/package-lock.json', 'web/index.html',
    'web/tsconfig.json', 'web/tsconfig.node.json', 'web/vite.config.ts',
    'benchmarks/chinese-reference-layout.mjs',
    'benchmarks/dictionary-navigation.mjs',
    'benchmarks/study-reliability.mjs', 'benchmarks/study-scheduling.mjs',
    'benchmarks/paged-browser-performance.mjs',
    'benchmarks/japanese-definitions.mjs', 'benchmarks/pitch-accent-browser.mjs',
    'benchmarks/jlpt-examples-browser.mjs',
}
UI_PREFIXES = ('web/src/', 'web/tests/', 'web/public/sdk/')
DOCUMENT_FILES = {'README.md', 'LICENSE', 'CITATION.cff'}
DOCUMENT_PREFIXES = ('docs/', 'validation/')
# The seed job executes both original seed stages and the strict cold join.
# Consolidating their runner does not make either the seed or cold optional.
# These are upstream jobs only; full-source separately requires its assembly
# step to succeed before restoring or publishing the accepted catalog.
FULL_BUILD_JOBS = {'cold', 'seed', 'quality', 'db-cache', 'json-cache'}


def valid_path(value):
    return (isinstance(value, str) and bool(value) and '\\' not in value
            and not any(ord(char) < 32 for char in value)
            and not PurePosixPath(value).is_absolute()
            and all(part not in ('', '.', '..') for part in value.split('/')))


def classify(paths, *, event='pull_request'):
    paths = list(paths)
    if event != 'pull_request':
        return {'scope': 'full', 'reason': 'Non-PR invocation requests complete verification',
                'changed_paths': paths}
    if not paths or not all(valid_path(path) for path in paths):
        return {'scope': 'full', 'reason': 'Empty or unsafe diff requires complete verification',
                'changed_paths': paths}
    ui = []
    for path in paths:
        if path in DOCUMENT_FILES or path.startswith(DOCUMENT_PREFIXES):
            continue
        if path in UI_FILES or path.startswith(UI_PREFIXES):
            ui.append(path)
            continue
        return {'scope': 'full', 'reason': 'Data, CI, or unclassified input changed',
                'changed_paths': paths}
    return {'scope': 'ui' if ui else 'none',
            'reason': ('UI-only change requires a verified complete catalog and real-data checks'
                       if ui else 'Documentation-only change'),
            'changed_paths': paths}


def changed_paths(repository, base, head):
    if not SHA.fullmatch(base) or not SHA.fullmatch(head):
        raise ValueError('PR diff requires exact commit SHAs')
    result = subprocess.run(
        ['git', '-C', str(repository), 'diff', '--name-only', '--no-renames', '-z',
         base + '...' + head, '--'], check=True, capture_output=True, timeout=30)
    if len(result.stdout) > 8 * 1024 * 1024:
        raise ValueError('PR diff exceeds the classification budget')
    return result.stdout.decode('utf-8', errors='strict').rstrip('\0').split('\0')


def gate(scope, full, results):
    """No missing, failed, cancelled, or unexpectedly skipped required job passes."""
    if scope not in ('none', 'ui', 'full') or type(full) is not bool:
        raise ValueError('invalid verification route')
    required = {'route'}
    skipped = set()
    if scope == 'none':
        if full:
            raise ValueError('documentation route cannot request a data comparison')
        skipped = FULL_BUILD_JOBS | {'browser'}
    elif full:
        required.update(FULL_BUILD_JOBS | {'browser'})
    else:
        if scope != 'ui':
            raise ValueError('full data scope cannot use the UI route')
        required.add('browser')
        skipped = FULL_BUILD_JOBS.copy()
    if set(results) != required | skipped:
        raise ValueError('verification job set is incomplete or unexpected')
    for name in sorted(required):
        if results[name] != 'success':
            raise ValueError('required verification job did not succeed: ' + name)
    for name in sorted(skipped):
        if results[name] != 'skipped':
            raise ValueError('unselected verification job has an unexpected result: ' + name)
    return {'passed': True, 'scope': scope, 'full': full,
            'required_jobs': sorted(required), 'skipped_jobs': sorted(skipped)}


def workflow_gate(needs):
    if not isinstance(needs, dict) or not isinstance(needs.get('route'), dict):
        raise ValueError('missing workflow route')
    route = needs['route'].get('outputs', {})
    if not isinstance(route, dict) or route.get('full') not in ('true', 'false'):
        raise ValueError('missing or malformed full-verification decision')
    return gate(route.get('scope', ''), route['full'] == 'true',
                {name: row['result'] for name, row in needs.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    route = sub.add_parser('classify')
    route.add_argument('--repository', type=Path, default=Path('.'))
    route.add_argument('--event', required=True)
    route.add_argument('--base', default='')
    route.add_argument('--head', default='')
    route.add_argument('--output', type=Path, required=True)
    route.add_argument('--github-output', type=Path)
    check = sub.add_parser('gate')
    check.add_argument('--scope', required=True)
    check.add_argument('--full', choices=('true', 'false'), required=True)
    check.add_argument('--results', required=True, help='JSON mapping of workflow job conclusions')
    args = parser.parse_args()
    if args.command == 'gate':
        try:
            print(json.dumps(gate(args.scope, args.full == 'true', json.loads(args.results))))
        except (ValueError, TypeError) as error:
            parser.exit(1, f'Verification gate rejected: {error}\n')
        return
    try:
        paths = changed_paths(args.repository, args.base, args.head) if args.event == 'pull_request' else []
        result = classify(paths, event=args.event)
    except (OSError, ValueError, UnicodeError, subprocess.SubprocessError):
        result = {'scope': 'full', 'reason': 'Diff could not be proved; complete verification required',
                  'changed_paths': []}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    if args.github_output:
        with args.github_output.open('a', encoding='utf-8') as stream:
            stream.write('scope=' + result['scope'] + '\n')
    print(json.dumps({'scope': result['scope'], 'reason': result['reason'],
                      'changed_files': len(result['changed_paths'])}, ensure_ascii=False))


if __name__ == '__main__':
    main()
