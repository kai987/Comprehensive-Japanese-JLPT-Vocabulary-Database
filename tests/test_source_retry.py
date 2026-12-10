"""Exercise the real downloader behind CI retry and deadline boundaries."""

import copy
import errno
import hashlib
import io
import json
import signal
import socket
import ssl
import tempfile
import time
import unittest
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from ci import source_retry as retry
from scripts import japanese_sources as sources


class Response(io.BytesIO):
    def __init__(self, data, url='https://sources.example/archive'):
        super().__init__(data)
        self.url = url

    def geturl(self):
        return self.url


@unittest.skipUnless(hasattr(signal, 'setitimer'), 'CI deadline requires POSIX timers')
class SourceRetryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.cache = self.root / 'cache'
        self.cache.mkdir()
        self.payloads = {name: (name + ': locked bytes').encode()
                         for name in sorted(sources.SOURCE_IDS)}
        self.lock = {'schema': 1, 'files': [
            {'id': name, 'filename': name + '.bin', 'bytes': len(data),
             'sha256': hashlib.sha256(data).hexdigest(),
             'url': 'https://sources.example/' + name + '?signature=do-not-log'}
            for name, data in self.payloads.items()]}
        self.lock_path = self.root / 'lock.json'
        self.write_lock(self.lock)
        patcher = patch.object(sources, 'LOCK_PATH', self.lock_path)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.report = {}
        self.log = io.StringIO()

    def write_lock(self, lock):
        self.lock_path.write_text(json.dumps(lock), encoding='utf-8')

    def valid_response(self, request, **_kwargs):
        spec = next(row for row in self.lock['files'] if row['url'] == request.full_url)
        return Response(self.payloads[spec['id']])

    def acquire(self, **kwargs):
        return retry.download_with_retry(self.cache, report=self.report, log=self.log, **kwargs)

    def cache_spec(self, spec):
        path = self.cache / spec['filename']
        path.write_bytes(self.payloads[spec['id']])
        return path

    def assert_no_staging(self):
        self.assertEqual(list(self.cache.glob('.ci-japanese-*')), [])

    def test_transient_failure_reuses_completed_archives_in_the_private_stage(self):
        requests = []
        second = self.lock['files'][1]

        def open_source(request, **kwargs):
            requests.append(request.full_url)
            if len(requests) == 2:
                raise urllib.error.HTTPError(request.full_url, 502, 'Bad Gateway', {}, io.BytesIO())
            return self.valid_response(request, **kwargs)

        with patch.object(sources.urllib.request, 'urlopen', side_effect=open_source), \
                patch.object(retry, 'retry_delay', return_value=0):
            result = self.acquire()
        self.assertEqual(requests, [self.lock['files'][0]['url'], second['url'],
                                    second['url'], self.lock['files'][2]['url']])
        self.assertEqual([row['outcome'] for row in self.report['attempts']], ['retry', 'success'])
        self.assertEqual(result, [retry.source_result(self.cache, row) for row in self.lock['files']])
        for row in self.lock['files']:
            self.assertEqual((self.cache / row['filename']).read_bytes(), self.payloads[row['id']])
        self.assertNotIn('do-not-log', self.log.getvalue())
        self.assert_no_staging()

    def test_complete_cache_verifies_without_copying_or_starting_a_download(self):
        paths = [self.cache_spec(row) for row in self.lock['files']]
        identities = [(path.stat().st_ino, path.stat().st_mtime_ns) for path in paths]
        old_partial = self.cache / '.wordnet.bin.old.partial'
        old_partial.write_bytes(b'pre-existing partial')
        with patch.object(sources, 'download_sources') as download, \
                patch.object(retry.shutil, 'copy2') as copy_file:
            self.acquire()
        download.assert_not_called()
        copy_file.assert_not_called()
        self.assertEqual(self.report['attempts'], [])
        self.assertTrue(all(row['cached'] for row in self.report['sources']))
        self.assertEqual(identities, [(path.stat().st_ino, path.stat().st_mtime_ns) for path in paths])
        self.assertEqual(old_partial.read_bytes(), b'pre-existing partial')
        self.assert_no_staging()

    def test_partial_cache_is_preserved_and_only_missing_archives_are_requested(self):
        first = self.lock['files'][0]
        existing = self.cache_spec(first)
        identity = (existing.stat().st_ino, existing.stat().st_mtime_ns)
        with patch.object(sources.urllib.request, 'urlopen', side_effect=self.valid_response) as request:
            self.acquire()
        self.assertEqual(request.call_count, 2)
        self.assertNotIn(first['url'], [call.args[0].full_url for call in request.call_args_list])
        self.assertEqual((existing.stat().st_ino, existing.stat().st_mtime_ns), identity)
        self.assert_no_staging()

    def test_error_classification_is_explicit_and_fails_closed(self):
        for error in (
            urllib.error.HTTPError('https://example.invalid', 429, '', {}, None),
            urllib.error.HTTPError('https://example.invalid', 500, '', {}, None),
            urllib.error.HTTPError('https://example.invalid', 503, '', {}, None),
            urllib.error.HTTPError('https://example.invalid', 504, '', {}, None),
            ConnectionResetError(), ConnectionAbortedError(), ConnectionRefusedError(),
            TimeoutError(), socket.gaierror(socket.EAI_AGAIN, 'temporary DNS'),
            urllib.error.URLError(TimeoutError()),
            urllib.error.URLError(OSError(errno.ENETUNREACH, 'network unavailable')),
        ):
            with self.subTest(error=repr(error)):
                self.assertTrue(retry.is_transient(error))
        for error in (
            urllib.error.HTTPError('https://example.invalid', 400, '', {}, None),
            urllib.error.HTTPError('https://example.invalid', 401, '', {}, None),
            urllib.error.HTTPError('https://example.invalid', 403, '', {}, None),
            urllib.error.HTTPError('https://example.invalid', 404, '', {}, None),
            ValueError('source SHA-256 mismatch'), ValueError('unsafe source file'),
            ValueError('source byte length mismatch'),
            OSError(errno.ENOSPC, 'disk full'), PermissionError(),
            urllib.error.URLError('timed out'),
            socket.gaierror(socket.EAI_NONAME, 'unknown host'),
            ssl.SSLCertVerificationError('certificate rejected'),
            urllib.error.URLError(ssl.SSLError('TLS protocol error')),
            retry.DownloadDeadlineExceeded('overall deadline'),
        ):
            with self.subTest(error=repr(error)):
                self.assertFalse(retry.is_transient(error))

    def test_connection_and_timeout_failures_retry_then_succeed(self):
        for number, error in enumerate((ConnectionResetError(), TimeoutError(),
                                        urllib.error.URLError(TimeoutError()))):
            with self.subTest(error=type(error).__name__):
                self.cache = self.root / ('network-' + str(number))
                self.cache.mkdir()
                calls = 0

                def open_source(request, **kwargs):
                    nonlocal calls
                    calls += 1
                    if calls == 1:
                        raise error
                    return self.valid_response(request, **kwargs)

                with patch.object(sources.urllib.request, 'urlopen', side_effect=open_source), \
                        patch.object(retry, 'retry_delay', return_value=0):
                    self.acquire()
                self.assertEqual(calls, 4)
                self.assertEqual(len(self.report['attempts']), 2)

    def test_http_client_error_is_not_retried_or_logged_with_a_signed_url(self):
        error = urllib.error.HTTPError(self.lock['files'][0]['url'], 403, '', {}, io.BytesIO())
        with patch.object(sources.urllib.request, 'urlopen', side_effect=error) as request, \
                patch.object(retry.time, 'sleep') as sleep:
            with self.assertRaises(urllib.error.HTTPError):
                self.acquire()
        self.assertEqual(request.call_count, 1)
        sleep.assert_not_called()
        self.assertEqual(self.report['attempts'][0]['outcome'], 'rejected')
        self.assertEqual(self.report['error']['http_status'], 403)
        self.assertEqual(self.report['error']['host'], 'sources.example')
        self.assertNotIn('signature', self.log.getvalue() + json.dumps(self.report))
        self.assert_no_staging()

    def test_content_length_hash_and_https_failures_never_retry(self):
        first = self.lock['files'][0]
        valid = self.payloads[first['id']]
        for data, url, message in (
            (valid + b'extra', 'https://sources.example', 'exceeds locked byte length'),
            (valid[:-1], 'https://sources.example', 'byte length mismatch'),
            (b'x' * len(valid), 'https://sources.example', 'SHA-256 mismatch'),
            (valid, 'http://sources.example', 'redirected away from HTTPS'),
        ):
            with self.subTest(message=message):
                with patch.object(sources.urllib.request, 'urlopen', return_value=Response(data, url)) as request, \
                        patch.object(retry.time, 'sleep') as sleep:
                    with self.assertRaisesRegex(ValueError, message):
                        self.acquire()
                self.assertEqual(request.call_count, 1)
                sleep.assert_not_called()
                self.assertEqual(len(self.report['attempts']), 1)
                self.assert_no_staging()
                self.assertEqual(list(self.cache.iterdir()), [])

    def test_invalid_existing_cache_is_never_replaced_or_downloaded(self):
        spec = self.lock['files'][0]
        path = self.cache / spec['filename']
        path.write_bytes(b'x' * spec['bytes'])
        original = (path.read_bytes(), path.stat().st_ino)
        with patch.object(sources.urllib.request, 'urlopen') as request:
            with self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
                self.acquire()
        request.assert_not_called()
        self.assertEqual((path.read_bytes(), path.stat().st_ino), original)
        self.assertEqual(self.report['attempts'], [])

    def test_unsafe_lock_and_symlink_cache_fail_without_network_requests(self):
        for key, value in (('filename', '../escape'), ('url', 'http://example.invalid/archive')):
            with self.subTest(key=key):
                lock = copy.deepcopy(self.lock)
                lock['files'][0][key] = value
                self.write_lock(lock)
                with patch.object(sources.urllib.request, 'urlopen') as request:
                    with self.assertRaises(ValueError):
                        self.acquire()
                request.assert_not_called()
                self.assertEqual(self.report['attempts'], [])
        self.write_lock(self.lock)
        target = self.cache_spec(self.lock['files'][0])
        linked = self.root / 'linked-cache'
        linked.symlink_to(self.cache, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'must not be a symlink'):
            retry.download_with_retry(linked, log=self.log)
        target.unlink()
        target.symlink_to(self.root / 'missing')
        with patch.object(sources.urllib.request, 'urlopen') as request:
            with self.assertRaisesRegex(ValueError, 'unsafe source file'):
                self.acquire()
        request.assert_not_called()
        self.assertTrue(target.is_symlink())

    def test_exhaustion_preserves_existing_files_and_removes_only_owned_partials(self):
        existing = self.cache_spec(self.lock['files'][0])
        original = existing.read_bytes()
        old_partial = self.cache / '.wordnet.bin.older.partial'
        old_partial.write_bytes(b'not created by this invocation')

        class ResetDuringRead(Response):
            def read(self, _size=-1):
                if self.tell() == 0:
                    return super().read(1)
                raise ConnectionResetError('connection reset after the first byte')

        def open_source(request, **_kwargs):
            spec = next(row for row in self.lock['files'] if row['url'] == request.full_url)
            return ResetDuringRead(self.payloads[spec['id']])

        with patch.object(sources.urllib.request, 'urlopen', side_effect=open_source) as request, \
                patch.object(retry, 'retry_delay', return_value=0):
            with self.assertRaises(ConnectionResetError):
                self.acquire()
        self.assertEqual(request.call_count, 3)
        self.assertEqual([row['outcome'] for row in self.report['attempts']],
                         ['retry', 'retry', 'exhausted'])
        self.assertEqual(existing.read_bytes(), original)
        self.assertEqual(old_partial.read_bytes(), b'not created by this invocation')
        self.assertEqual({path.name for path in self.cache.iterdir()}, {existing.name, old_partial.name})

    def test_real_deadline_interrupts_a_blocking_response_and_restores_signal_state(self):
        existing = self.cache_spec(self.lock['files'][0])
        old_partial = self.cache / '.wordnet.bin.older.partial'
        old_partial.write_bytes(b'preserve me')
        prior_handler = signal.getsignal(signal.SIGALRM)
        reader, writer = socket.socketpair()
        self.addCleanup(reader.close)
        self.addCleanup(writer.close)
        reader.settimeout(5)
        writer.sendall(b'x')

        class BlockingRead(Response):
            def read(self, _size=-1):
                return reader.recv(1)

        started = time.monotonic()
        with patch.object(sources.urllib.request, 'urlopen', return_value=BlockingRead(b'payload')) as request:
            with self.assertRaises(retry.DownloadDeadlineExceeded):
                self.acquire(deadline_seconds=0.08)
        self.assertLess(time.monotonic() - started, 2)
        self.assertEqual(request.call_count, 1)
        self.assertEqual(self.report['outcome'], 'deadline')
        self.assertEqual(self.report['attempts'][0]['outcome'], 'deadline')
        self.assertIs(signal.getsignal(signal.SIGALRM), prior_handler)
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL), (0, 0))
        self.assertTrue(existing.is_file())
        self.assertEqual(old_partial.read_bytes(), b'preserve me')
        self.assert_no_staging()

    def test_deadline_also_interrupts_backoff(self):
        actual_sleep = time.sleep

        def delayed_sleep(_seconds):
            actual_sleep(5)

        with patch.object(sources.urllib.request, 'urlopen', side_effect=TimeoutError()), \
                patch.object(retry, 'retry_delay', return_value=0.01), \
                patch.object(retry.time, 'sleep', side_effect=delayed_sleep):
            with self.assertRaises(retry.DownloadDeadlineExceeded):
                self.acquire(deadline_seconds=0.08)
        self.assertEqual(len(self.report['attempts']), 1)
        self.assertEqual(self.report['outcome'], 'deadline')
        self.assert_no_staging()

    def test_retry_after_is_respected_within_the_budget_and_cannot_extend_it(self):
        error = urllib.error.HTTPError('https://sources.example', 429, '', {'Retry-After': '20'}, None)
        with patch.object(retry.random, 'uniform', return_value=0):
            self.assertEqual(retry.retry_delay(error, 1), 20)
            error.headers['Retry-After'] = 'Thu, 01 Jan 1970 00:01:40 GMT'
            with patch.object(retry.time, 'time', return_value=80):
                self.assertEqual(retry.retry_delay(error, 1), 20)
            error.headers['Retry-After'] = 'garbage'
            self.assertEqual(retry.retry_delay(error, 1), 2)
        error.headers['Retry-After'] = '999999'
        with patch.object(sources.urllib.request, 'urlopen', side_effect=error) as request, \
                patch.object(retry.time, 'sleep') as sleep:
            with self.assertRaisesRegex(retry.DownloadDeadlineExceeded, 'remaining acquisition deadline'):
                self.acquire(deadline_seconds=1)
        sleep.assert_not_called()
        self.assertEqual(request.call_count, 1)
        self.assertEqual(self.report['outcome'], 'deadline')

    def test_existing_timer_is_rejected_and_not_replaced(self):
        prior_handler = signal.getsignal(signal.SIGALRM)
        signal.setitimer(signal.ITIMER_REAL, 10)
        try:
            with self.assertRaisesRegex(RuntimeError, 'existing real-time timer'):
                self.acquire()
            remaining, interval = signal.getitimer(signal.ITIMER_REAL)
            self.assertGreater(remaining, 0)
            self.assertLessEqual(remaining, 10)
            self.assertEqual(interval, 0)
            self.assertIs(signal.getsignal(signal.SIGALRM), prior_handler)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)

    def test_non_main_thread_is_rejected_before_network_or_file_mutation(self):
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(self.acquire)
            with self.assertRaisesRegex(RuntimeError, 'main thread'):
                future.result(timeout=2)
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_concurrent_valid_destination_is_verified_without_overwriting(self):
        first = self.lock['files'][0]
        for row in self.lock['files'][1:]:
            self.cache_spec(row)
        identity = None

        def open_source(request, **kwargs):
            nonlocal identity
            path = self.cache_spec(first)
            identity = (path.stat().st_ino, path.stat().st_mtime_ns)
            return self.valid_response(request, **kwargs)

        with patch.object(sources.urllib.request, 'urlopen', side_effect=open_source):
            self.acquire()
        path = self.cache / first['filename']
        self.assertEqual((path.stat().st_ino, path.stat().st_mtime_ns), identity)
        self.assertEqual(path.read_bytes(), self.payloads[first['id']])
        self.assert_no_staging()

    def test_concurrent_conflicting_destination_is_rejected_and_preserved(self):
        first = self.lock['files'][0]
        for row in self.lock['files'][1:]:
            self.cache_spec(row)

        def open_source(request, **kwargs):
            (self.cache / first['filename']).write_bytes(b'conflicting bytes')
            return self.valid_response(request, **kwargs)

        with patch.object(sources.urllib.request, 'urlopen', side_effect=open_source) as request:
            with self.assertRaisesRegex(ValueError, 'byte length mismatch'):
                self.acquire()
        self.assertEqual(request.call_count, 1)
        self.assertEqual((self.cache / first['filename']).read_bytes(), b'conflicting bytes')
        self.assertEqual(len(self.report['attempts']), 1)
        self.assert_no_staging()

    def test_configuration_cannot_disable_or_unbound_the_limits(self):
        for kwargs in ({'attempts': 0}, {'attempts': 4}, {'attempts': True},
                       {'deadline_seconds': 0}, {'deadline_seconds': 181},
                       {'deadline_seconds': float('inf')}, {'deadline_seconds': float('nan')},
                       {'deadline_seconds': True}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    self.acquire(**kwargs)
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_cli_keeps_machine_readable_evidence_on_success_and_failure(self):
        output = self.root / 'report.json'
        with patch.object(sources.urllib.request, 'urlopen', side_effect=self.valid_response), \
                redirect_stdout(io.StringIO()) as stdout, redirect_stderr(io.StringIO()):
            status = retry.main(['--directory', str(self.cache), '--report', str(output)])
        self.assertEqual(status, 0)
        self.assertEqual(json.loads(output.read_text())['outcome'], 'success')
        self.assertEqual(len(json.loads(stdout.getvalue())), 3)
        first = self.cache / self.lock['files'][0]['filename']
        first.write_bytes(b'bad cache')
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            status = retry.main(['--directory', str(self.cache), '--report', str(output)])
        self.assertEqual(status, 1)
        report = json.loads(output.read_text())
        self.assertEqual(report['outcome'], 'failure')
        self.assertEqual(report['attempts'], [])
        self.assertIn('byte length mismatch', report['error']['message'])

    def test_cli_writes_deadline_evidence_and_returns_failure(self):
        output = self.root / 'deadline.json'

        class BlockingOpen:
            def __call__(self, *_args, **_kwargs):
                time.sleep(5)
                raise AssertionError('overall deadline did not interrupt connection setup')

        with patch.object(sources.urllib.request, 'urlopen', side_effect=BlockingOpen()), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            status = retry.main(['--directory', str(self.cache), '--report', str(output),
                                 '--deadline-seconds', '0.08'])
        self.assertEqual(status, 1)
        report = json.loads(output.read_text())
        self.assertEqual(report['outcome'], 'deadline')
        self.assertEqual(report['attempts'][0]['outcome'], 'deadline')
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL), (0, 0))
        self.assert_no_staging()


if __name__ == '__main__':
    unittest.main()
