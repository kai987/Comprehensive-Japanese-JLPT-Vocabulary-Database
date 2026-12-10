"""Impact routing must retain the required checks for every meaningful diff."""

import subprocess
import tempfile
from pathlib import Path
import unittest

from ci.impact import changed_paths, classify, gate, workflow_gate


class ImpactTests(unittest.TestCase):
    def test_frontend_and_real_browser_changes_require_real_data(self):
        for path in ('web/src/App.tsx', 'web/tests/catalog.test.ts',
                     'web/public/sdk/v1/index.js', 'web/package-lock.json',
                     'benchmarks/jlpt-examples-browser.mjs'):
            with self.subTest(path=path):
                self.assertEqual(classify(['README.md', path])['scope'], 'ui')

    def test_unknown_inputs_data_and_workflows_require_full(self):
        for path in ('scripts/japanese-learning-supplements.json',
                     'requirements.txt', 'ci/frozen-source-pair.json', 'ci/impact.py',
                     '.github/workflows/data-build-performance.yml',
                     'benchmarks/japanese_catalog_audit.py', 'tests/test_pitch_accent.py',
                     'web/unknown-plugin.js', 'new-data.json', 'AGENTS.md'):
            with self.subTest(path=path):
                self.assertEqual(classify(['web/src/App.tsx', path])['scope'], 'full')

    def test_document_only_and_non_pr_routes(self):
        self.assertEqual(classify(['docs/ci.md', 'validation/receipt.json'])['scope'], 'none')
        for event in ('workflow_dispatch', 'workflow_call', 'push', ''):
            self.assertEqual(classify(['README.md'], event=event)['scope'], 'full')

    def test_ambiguous_paths_do_not_suppress_checks(self):
        for paths in ([], [''], ['docs/../scripts/build.py'], ['/web/src/x.ts'],
                      ['web//src/a.ts'], ['web/src/a\n.ts'], ['docs\\a.md']):
            with self.subTest(paths=paths):
                self.assertEqual(classify(paths)['scope'], 'full')

    def test_renaming_a_data_input_into_docs_still_runs_full(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def git(*args):
                return subprocess.run(['git', '-C', str(root), *args], check=True,
                                      capture_output=True, text=True).stdout.strip()
            git('init')
            git('config', 'user.name', 'Test')
            git('config', 'user.email', 'test@example.invalid')
            (root / 'scripts').mkdir()
            (root / 'scripts/data.json').write_text('{"example":true}')
            git('add', '.')
            git('commit', '-m', 'base')
            base = git('rev-parse', 'HEAD')
            (root / 'docs').mkdir()
            (root / 'scripts/data.json').rename(root / 'docs/data.json')
            git('add', '-A')
            git('commit', '-m', 'move')
            paths = changed_paths(root, base, git('rev-parse', 'HEAD'))
            self.assertEqual(set(paths), {'scripts/data.json', 'docs/data.json'})
            self.assertEqual(classify(paths)['scope'], 'full')


class GateTests(unittest.TestCase):
    # These are the actual aggregate job IDs passed by Actions' toJSON(needs).
    full_jobs = {'route', 'cold', 'seed', 'quality', 'db-cache',
                 'json-cache', 'browser'}

    def test_missing_or_malformed_workflow_decision_never_becomes_false(self):
        needs = {key: {'result': 'success' if key in ('route', 'browser') else 'skipped'}
                 for key in self.full_jobs}
        for value in (None, '', False, 'False', 'unexpected'):
            needs['route']['outputs'] = {'scope': 'ui', 'full': value}
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, 'decision'):
                    workflow_gate(needs)
        needs['route']['outputs']['full'] = 'false'
        self.assertTrue(workflow_gate(needs)['passed'])

    def test_only_expected_successful_jobs_pass(self):
        all_jobs = dict.fromkeys(self.full_jobs, 'success')
        self.assertTrue(gate('full', True, all_jobs)['passed'])
        self.assertTrue(gate('ui', True, all_jobs)['passed'])  # verified catalog miss
        ui = {name: 'success' if name in ('route', 'browser') else 'skipped'
              for name in self.full_jobs}
        self.assertTrue(gate('ui', False, ui)['passed'])
        docs = {**ui, 'browser': 'skipped'}
        self.assertTrue(gate('none', False, docs)['passed'])
        for name in all_jobs:
            for result in ('failure', 'cancelled', 'skipped', ''):
                with self.subTest(name=name, result=result):
                    with self.assertRaises(ValueError):
                        gate('full', True, {**all_jobs, name: result})

    def test_missing_route_wrong_scope_and_missing_jobs_fail(self):
        jobs = dict.fromkeys(self.full_jobs, 'success')
        for scope, full, results in (
                ('', True, jobs), ('full', False, jobs), ('none', True, jobs),
                ('full', True, {k: v for k, v in jobs.items() if k != 'quality'}),
                ('full', True, {**jobs, 'extra': 'success'})):
            with self.subTest(scope=scope, full=full, results=results):
                with self.assertRaises(ValueError):
                    gate(scope, full, results)

    def test_parallel_quality_and_json_recovery_are_still_mandatory(self):
        needs = {key: {'result': 'success'} for key in self.full_jobs}
        needs['route']['outputs'] = {'scope': 'full', 'full': 'true'}
        for name in ('cold', 'quality', 'seed', 'json-cache'):
            with self.subTest(name=name):
                needs[name]['result'] = 'failure'
                with self.assertRaisesRegex(ValueError, name):
                    workflow_gate(needs)
                needs[name]['result'] = 'success'
        self.assertTrue(workflow_gate(needs)['passed'])

    def test_old_job_set_cannot_accidentally_omit_the_new_gates(self):
        old_jobs = dict.fromkeys(('route', 'seed', 'cache', 'assemble', 'browser'), 'success')
        with self.assertRaisesRegex(ValueError, 'job set'):
            gate('full', True, old_jobs)

    def test_standalone_seed_jobs_cannot_replace_or_extend_the_combined_seed(self):
        current = dict.fromkeys(self.full_jobs, 'success')
        for names in ({'db-seed'}, {'json-seed'}, {'db-seed', 'json-seed'}):
            for keep_seed in (False, True):
                jobs = {name: result for name, result in current.items()
                        if keep_seed or name != 'seed'}
                jobs.update(dict.fromkeys(names, 'success'))
                with self.subTest(names=names, keep_seed=keep_seed):
                    with self.assertRaisesRegex(ValueError, 'job set'):
                        gate('full', True, jobs)

    def test_inline_assembly_is_not_an_upstream_job_on_any_route(self):
        for scope, full in (('full', True), ('ui', True), ('ui', False), ('none', False)):
            jobs = {name: ('success' if full or name == 'route'
                           or (scope == 'ui' and name == 'browser') else 'skipped')
                    for name in self.full_jobs}
            with self.subTest(scope=scope, full=full):
                self.assertTrue(gate(scope, full, jobs)['passed'])
                for result in ('success', 'skipped', 'failure', 'cancelled'):
                    with self.assertRaisesRegex(ValueError, 'job set'):
                        gate(scope, full, {**jobs, 'assemble': result})


if __name__ == '__main__':
    unittest.main()
