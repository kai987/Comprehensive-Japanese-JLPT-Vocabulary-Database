import contextlib
import copy
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from ci import run_artifacts, wait_run_artifact as waiter


class WaitRunArtifactTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.output = self.root / 'result'
        self.archive = self.root / 'result.zip'
        self.body = b'{"stage":"cold","equivalent":true}\n'
        with zipfile.ZipFile(self.archive, 'w') as archive:
            archive.writestr('cold.json', self.body)
        self.run = {'id': 12, 'run_attempt': 2, 'head_sha': 'a' * 40,
                    'repository': {'full_name': 'owner/repo'},
                    'status': 'in_progress', 'conclusion': None}
        self.row = {'id': 8, 'name': 'ci-cold-result-12-2', 'expired': False,
                    'workflow_run': {'id': 12, 'head_sha': self.run['head_sha']},
                    'size_in_bytes': self.archive.stat().st_size,
                    'digest': 'sha256:' + hashlib.sha256(self.archive.read_bytes()).hexdigest()}
        self.present = {'total_count': 1, 'artifacts': [self.row]}
        self.absent = {'total_count': 0, 'artifacts': []}
        self.job = {'name': 'cold', 'run_id': 12, 'run_attempt': 2,
                    'head_sha': self.run['head_sha'], 'status': 'in_progress', 'conclusion': None}
        self.jobs = {'total_count': 1, 'jobs': [self.job]}
        self.options = {'repository': 'owner/repo', 'run_id': 12, 'attempt': 2,
                        'name': 'ci-cold-result-12-2', 'output': self.output,
                        'members': ['cold.json'], 'producer_job': 'cold', 'timeout_seconds': 12}

    @contextlib.contextmanager
    def remote(self, *, listings=None, runs=None, jobs=None, download=None):
        replies = {'run': list(runs if runs is not None else [self.run]),
                   'artifacts': list(listings if listings is not None else [self.present]),
                   'jobs': list(jobs if jobs is not None else [self.jobs])}
        self.requests = []
        self.downloads = []
        self.sleeps = []
        self.elapsed = 0

        def api(path, *, timeout):
            self.requests.append((path, timeout))
            kind = 'artifacts' if '/artifacts?' in path else 'jobs' if '/jobs?' in path else 'run'
            queue = replies[kind]
            value = queue.pop(0) if len(queue) > 1 else queue[0]
            if isinstance(value, BaseException):
                raise value
            return copy.deepcopy(value)

        def fetch(repository, metadata, destination, members, *, timeout):
            self.downloads.append((repository, metadata, timeout))
            if download is not None:
                return download(repository, metadata, destination, members, timeout=timeout)
            return run_artifacts.extract(self.archive, destination, metadata, members)

        def sleep(seconds):
            self.sleeps.append(seconds)
            self.elapsed += seconds

        with patch.object(waiter, 'api_json', side_effect=api), \
                patch.object(waiter, 'download', side_effect=fetch), \
                patch.object(waiter.time, 'monotonic', side_effect=lambda: self.elapsed), \
                patch.object(waiter.time, 'sleep', side_effect=sleep):
            yield

    def test_absent_then_ready_accepts_running_workflow_and_publishes_exact_member(self):
        with self.remote(listings=[self.absent, self.present]):
            result = waiter.wait_for_artifact(**self.options)
        self.assertEqual(self.sleeps, [5])
        self.assertEqual((self.output / 'cold.json').read_bytes(), self.body)
        self.assertEqual(result['members']['cold.json']['sha256'], hashlib.sha256(self.body).hexdigest())
        self.assertEqual(result['repository'], 'owner/repo')
        self.assertEqual((result['run_id'], result['run_attempt'], result['head_sha']),
                         (12, 2, self.run['head_sha']))
        self.assertEqual(result['producer_job'], 'cold')
        self.assertEqual(len(self.downloads), 1)
        self.assertTrue(all(0 < seconds <= 12 for _, seconds in self.requests))
        self.assertEqual(self.downloads[0][2], 7)
        self.assertIn('/repos/owner/repo/actions/runs/12/attempts/2/jobs?per_page=100',
                      [path for path, _ in self.requests])

    def test_missing_producer_can_appear_while_artifact_is_still_absent(self):
        with self.remote(listings=[self.absent, self.present],
                         jobs=[{'total_count': 0, 'jobs': []}, self.jobs]):
            waiter.wait_for_artifact(**self.options)
        self.assertEqual(self.sleeps, [5])

    def test_successful_producer_can_wait_for_artifact_metadata_to_propagate(self):
        job = {**self.job, 'status': 'completed', 'conclusion': 'success'}
        with self.remote(listings=[self.absent, self.present],
                         jobs=[{'total_count': 1, 'jobs': [job]}]):
            waiter.wait_for_artifact(**self.options)
        self.assertEqual(self.sleeps, [5])
        self.assertTrue((self.output / 'cold.json').is_file())

    def test_only_absence_is_retried_until_one_fixed_deadline(self):
        with self.remote(listings=[self.absent]):
            with self.assertRaisesRegex(TimeoutError, 'timed out waiting'):
                waiter.wait_for_artifact(**self.options)
        self.assertEqual(self.sleeps, [5, 5, 2])
        self.assertEqual(self.elapsed, 12)
        self.assertEqual(self.downloads, [])
        self.assertFalse(self.output.exists())

    def test_completed_successful_workflow_cannot_wait_for_a_missing_result(self):
        run = {**self.run, 'status': 'completed', 'conclusion': 'success'}
        with self.remote(runs=[run], listings=[self.absent]):
            with self.assertRaisesRegex(ValueError, 'completed workflow is missing'):
                waiter.wait_for_artifact(**self.options)
        self.assertEqual(self.sleeps, [])

    def test_failed_cancelled_or_skipped_producer_rejects_even_a_present_result(self):
        for conclusion in ('failure', 'cancelled', 'timed_out', 'skipped'):
            for listing in (self.absent, self.present):
                with self.subTest(conclusion=conclusion, absent=listing == self.absent):
                    job = {**self.job, 'status': 'completed', 'conclusion': conclusion}
                    with self.remote(listings=[listing], jobs=[{'total_count': 1, 'jobs': [job]}]):
                        with self.assertRaisesRegex(ValueError, 'producer job did not succeed'):
                            waiter.wait_for_artifact(**self.options)
                    self.assertEqual(self.sleeps, [])
                    self.assertEqual(self.downloads, [])
                    self.assertFalse(self.output.exists())

    def test_invalid_artifact_metadata_fails_without_retry_or_download(self):
        invalid = [
            {'total_count': 2, 'artifacts': [self.row, self.row]},
            {'total_count': 0, 'artifacts': [self.row]},
            {'total_count': 1, 'artifacts': []},
            {'total_count': 0},
            {'total_count': False, 'artifacts': []},
        ]
        for key, value in [('expired', True), ('name', 'ci-cold-result-12-1'),
                           ('digest', None), ('size_in_bytes', run_artifacts.MAX_BYTES + 1),
                           ('workflow_run', {'id': 13, 'head_sha': self.run['head_sha']}),
                           ('workflow_run', {'id': 12, 'head_sha': 'b' * 40})]:
            invalid.append({'total_count': 1, 'artifacts': [{**self.row, key: value}]})
        for listing in invalid:
            with self.subTest(listing=listing):
                with self.remote(listings=[listing]):
                    with self.assertRaises(ValueError):
                        waiter.wait_for_artifact(**self.options)
                self.assertEqual(self.sleeps, [])
                self.assertEqual(self.downloads, [])
                self.assertFalse(self.output.exists())

    def test_run_and_producer_identities_are_checked_even_when_artifact_is_absent(self):
        for key, value in [('id', 13), ('run_attempt', 3), ('head_sha', None),
                           ('head_sha', ''), ('repository', {'full_name': 'other/repo'})]:
            with self.subTest(run_field=key):
                with self.remote(runs=[{**self.run, key: value}], listings=[self.absent]):
                    with self.assertRaises(ValueError):
                        waiter.wait_for_artifact(**self.options)
                self.assertEqual(self.sleeps, [])
        for key, value in [('run_id', 13), ('run_attempt', 1), ('head_sha', 'b' * 40)]:
            with self.subTest(job_field=key):
                jobs = {'total_count': 1, 'jobs': [{**self.job, key: value}]}
                with self.remote(listings=[self.absent], jobs=[jobs]):
                    with self.assertRaisesRegex(ValueError, 'producer job identity mismatch'):
                        waiter.wait_for_artifact(**self.options)
                self.assertEqual(self.sleeps, [])

    def test_ambiguous_incomplete_or_missing_producer_metadata_fails(self):
        cases = [{'total_count': 2, 'jobs': [self.job, self.job]},
                 {'total_count': 2, 'jobs': [self.job]}, {'total_count': 0, 'jobs': []}]
        for jobs in cases:
            with self.subTest(jobs=jobs):
                with self.remote(jobs=[jobs]):
                    with self.assertRaises(ValueError):
                        waiter.wait_for_artifact(**self.options)
                self.assertEqual(self.sleeps, [])
                self.assertEqual(self.downloads, [])

    def test_head_change_during_wait_cannot_be_accepted_as_a_new_valid_identity(self):
        with self.remote(listings=[self.absent, self.present],
                         runs=[self.run, {**self.run, 'head_sha': 'b' * 40}]):
            with self.assertRaisesRegex(ValueError, 'workflow head changed'):
                waiter.wait_for_artifact(**self.options)
        self.assertEqual(self.sleeps, [5])
        self.assertEqual(self.downloads, [])

    def test_gh_errors_are_propagated_without_retry(self):
        for phase in ('runs', 'listings', 'jobs'):
            with self.subTest(phase=phase):
                error = subprocess.CalledProcessError(1, ['gh', 'api'], stderr='HTTP 403')
                with self.remote(**{phase: [error]}):
                    with self.assertRaises(subprocess.CalledProcessError) as caught:
                        waiter.wait_for_artifact(**self.options)
                self.assertIs(caught.exception, error)
                self.assertEqual(self.sleeps, [])
                self.assertEqual(self.downloads, [])

    def test_bad_zip_digest_and_member_allowlist_never_publish(self):
        for mutation in ('digest', 'member'):
            with self.subTest(mutation=mutation):
                if mutation == 'digest':
                    row = {**self.row, 'digest': 'sha256:' + '0' * 64}
                else:
                    with zipfile.ZipFile(self.archive, 'w') as archive:
                        archive.writestr('../cold.json', self.body)
                    row = {**self.row, 'size_in_bytes': self.archive.stat().st_size,
                           'digest': 'sha256:' + hashlib.sha256(self.archive.read_bytes()).hexdigest()}
                with self.remote(listings=[{'total_count': 1, 'artifacts': [row]}]):
                    with self.assertRaises(ValueError):
                        waiter.wait_for_artifact(**self.options)
                self.assertEqual(self.sleeps, [])
                self.assertFalse(self.output.exists())
                self.assertEqual(list(self.root.glob('waiting-result-*')), [])

    def test_download_timeout_and_post_download_failure_leave_no_output(self):
        def slow_download(_repository, metadata, destination, members, **_kwargs):
            result = run_artifacts.extract(self.archive, destination, metadata, members)
            self.elapsed = 12
            return result

        with self.remote(download=slow_download):
            with self.assertRaises(TimeoutError):
                waiter.wait_for_artifact(**self.options)
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.root.glob('waiting-result-*')), [])
        failed = {'total_count': 1, 'jobs': [{**self.job, 'status': 'completed', 'conclusion': 'failure'}]}
        with self.remote(jobs=[self.jobs, failed]):
            with self.assertRaisesRegex(ValueError, 'producer job did not succeed'):
                waiter.wait_for_artifact(**self.options)
        self.assertFalse(self.output.exists())
        with self.remote(runs=[self.run, {**self.run, 'run_attempt': 3}]):
            with self.assertRaisesRegex(ValueError, 'workflow run or attempt changed'):
                waiter.wait_for_artifact(**self.options)
        self.assertFalse(self.output.exists())

    def test_cli_receipt_and_github_outputs_are_written_only_after_acceptance(self):
        github_output = self.root / 'github-output'
        arguments = ['wait_run_artifact.py', '--repository', 'owner/repo', '--run-id', '12',
                     '--attempt', '2', '--name', self.row['name'], '--output', str(self.output),
                     '--members', 'cold.json', '--producer-job', 'cold', '--timeout-seconds', '12',
                     '--github-output', str(github_output)]
        failed = {'total_count': 1, 'jobs': [{**self.job, 'status': 'completed', 'conclusion': 'cancelled'}]}
        stdout, stderr = io.StringIO(), io.StringIO()
        with self.remote(jobs=[self.jobs, failed]), patch('sys.argv', arguments), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as caught:
                waiter.main()
        self.assertEqual(caught.exception.code, 1)
        self.assertIn('producer job did not succeed', stderr.getvalue())
        self.assertEqual(stdout.getvalue(), '')
        self.assertFalse(github_output.exists())
        self.assertFalse(self.output.exists())
        with self.remote(), patch('sys.argv', arguments), contextlib.redirect_stdout(stdout):
            waiter.main()
        receipt = json.loads(stdout.getvalue())
        outputs = dict(line.split('=', 1) for line in github_output.read_text().splitlines())
        self.assertEqual(json.loads(outputs['receipt']), receipt)
        self.assertEqual(outputs['cold_sha256'], hashlib.sha256(self.body).hexdigest())
        self.assertEqual(outputs['artifact_id'], '8')

    def test_invalid_request_is_rejected_before_network_calls(self):
        for key, value in [('run_id', True), ('attempt', 0), ('timeout_seconds', 0),
                           ('timeout_seconds', 601), ('name', 'ci-cold-result-12-1'),
                           ('members', ['../cold.json']), ('members', ['cold.json', 'cold.json'])]:
            with self.subTest(key=key, value=value):
                with self.remote():
                    with self.assertRaises(ValueError):
                        waiter.wait_for_artifact(**{**self.options, key: value})
                self.assertEqual(self.requests, [])


if __name__ == '__main__':
    unittest.main()
