"""Bounded CI acquisition around the unchanged production source downloader.

The GitHub runner is POSIX. A main-thread real-time alarm bounds the complete
operation, including response reads and backoff, rather than resetting a socket
timeout for each read. Only a private staging directory is cleaned on failure.
"""

import argparse
import errno
import json
import math
import os
import random
import shutil
import signal
import socket
import ssl
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
from contextlib import contextmanager
from email.utils import parsedate_to_datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import japanese_sources


MAX_ATTEMPTS = 3
MAX_DEADLINE_SECONDS = 180
NETWORK_ERRNOS = {
    errno.ECONNABORTED, errno.ECONNREFUSED, errno.ECONNRESET, errno.ETIMEDOUT,
    errno.ENETDOWN, errno.ENETRESET, errno.ENETUNREACH, errno.EHOSTUNREACH,
    errno.EPIPE,
}


class DownloadDeadlineExceeded(BaseException):
    """An alarm must not become an ordinary retryable socket timeout."""


@contextmanager
def wall_deadline(seconds):
    if (not hasattr(signal, 'setitimer') or not hasattr(signal, 'SIGALRM')
            or threading.current_thread() is not threading.main_thread()):
        raise RuntimeError('source acquisition requires POSIX SIGALRM in the main thread')
    if any(signal.getitimer(signal.ITIMER_REAL)):
        raise RuntimeError('source acquisition refuses an existing real-time timer')
    previous_handler = signal.getsignal(signal.SIGALRM)

    def expired(_signum, _frame):
        raise DownloadDeadlineExceeded('Japanese source acquisition deadline exceeded')

    signal.signal(signal.SIGALRM, expired)
    try:
        signal.setitimer(signal.ITIMER_REAL, seconds)
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous_handler)


def is_transient(error):
    """Classify exception types/codes, never human error-message substrings."""
    if isinstance(error, urllib.error.HTTPError):
        return error.code == 429 or 500 <= error.code <= 599
    # Certificate/protocol failures are not repaired by acquisition retries.
    if isinstance(error, ssl.SSLError):
        return False
    if isinstance(error, urllib.error.URLError):
        return isinstance(error.reason, BaseException) and is_transient(error.reason)
    if isinstance(error, socket.gaierror):
        return error.errno == socket.EAI_AGAIN
    return (isinstance(error, (ConnectionError, TimeoutError))
            or isinstance(error, OSError) and error.errno in NETWORK_ERRNOS)


def error_record(error):
    record = {'type': type(error).__name__, 'transient': is_transient(error)}
    if isinstance(error, urllib.error.HTTPError):
        record['http_status'] = error.code
        # Redirects can contain signed queries; only the public hostname is logged.
        record['host'] = urllib.parse.urlsplit(error.url).hostname
    elif isinstance(error, urllib.error.URLError):
        record['reason_type'] = type(error.reason).__name__
    elif isinstance(error, (ValueError, RuntimeError, DownloadDeadlineExceeded)):
        record['message'] = str(error)
    elif isinstance(error, OSError):
        record['errno'] = error.errno
    return record


def retry_delay(error, attempt):
    delay = min(2 ** attempt, 8) + random.uniform(0, 0.5)
    if isinstance(error, urllib.error.HTTPError) and error.headers is not None:
        value = error.headers.get('Retry-After', '')
        try:
            requested = float(value)
        except ValueError:
            try:
                requested = parsedate_to_datetime(value).timestamp() - time.time()
            except (TypeError, ValueError, OverflowError):
                requested = 0
        if math.isfinite(requested):
            delay = max(delay, requested)
    return delay


def emit(log, event):
    print('japanese-source-retry ' + json.dumps(event, sort_keys=True), file=log, flush=True)


def source_result(directory, spec):
    return {'id': spec['id'], 'file': str(directory / spec['filename']),
            'bytes': spec['bytes'], 'sha256': spec['sha256']}


def acquire_staged(directory, *, attempts, started, deadline_seconds, report, log):
    for attempt in range(1, attempts + 1):
        attempt_started = time.monotonic()
        record = {'attempt': attempt, 'outcome': 'running',
                  'started_elapsed_seconds': round(attempt_started - started, 6)}
        report['attempts'].append(record)
        emit(log, {'event': 'attempt-start', **record})
        try:
            japanese_sources.download_sources(directory)
        except Exception as error:
            record.update(outcome='retry' if is_transient(error) else 'rejected',
                          error=error_record(error),
                          elapsed_seconds=round(time.monotonic() - attempt_started, 6))
            delay = retry_delay(error, attempt) if is_transient(error) else None
            if isinstance(error, urllib.error.HTTPError):
                error.close()
            if not is_transient(error) or attempt == attempts:
                if is_transient(error):
                    record['outcome'] = 'exhausted'
                emit(log, {'event': 'attempt-finish', **record})
                raise
            remaining = deadline_seconds - (time.monotonic() - started)
            if delay >= remaining:
                record['outcome'] = 'deadline'
                emit(log, {'event': 'attempt-finish', **record})
                raise DownloadDeadlineExceeded('retry delay exceeds the remaining acquisition deadline')
            record['backoff_seconds'] = round(delay, 6)
            emit(log, {'event': 'attempt-finish', **record})
            time.sleep(delay)
        else:
            record.update(outcome='success',
                          elapsed_seconds=round(time.monotonic() - attempt_started, 6))
            emit(log, {'event': 'attempt-finish', **record})
            return


def download_with_retry(directory, *, attempts=MAX_ATTEMPTS,
                        deadline_seconds=MAX_DEADLINE_SECONDS, report=None, log=None):
    """Verify existing archives, acquire missing ones, and never replace a cache file.

    A complete cache takes the verification-only path. On a miss, completed
    staged archives survive transient failures within this invocation. Atomic
    hard-link publication cannot overwrite a concurrently appearing destination;
    that destination must independently pass the original production verifier.
    """
    if type(attempts) is not int or not 1 <= attempts <= MAX_ATTEMPTS:
        raise ValueError('attempts must be between 1 and 3')
    if (type(deadline_seconds) not in (int, float) or not math.isfinite(deadline_seconds)
            or not 0 < deadline_seconds <= MAX_DEADLINE_SECONDS):
        raise ValueError('deadline must be positive and at most 180 seconds')
    report = {} if report is None else report
    log = sys.stderr if log is None else log
    started = time.monotonic()
    report.update(schema=1, max_attempts=attempts, deadline_seconds=deadline_seconds,
                  attempts=[], outcome='running')
    try:
        with wall_deadline(deadline_seconds):
            directory = Path(directory)
            if directory.is_symlink():
                raise ValueError('source cache must not be a symlink')
            directory.mkdir(parents=True, exist_ok=True)
            specs = japanese_sources.load_lock()['files']
            missing = []
            report['sources'] = []
            for spec in specs:
                path = directory / spec['filename']
                present = path.exists() or path.is_symlink()
                report['sources'].append({'id': spec['id'], 'filename': spec['filename'],
                                          'bytes': spec['bytes'], 'sha256': spec['sha256'],
                                          'cached': present})
                if present:
                    japanese_sources._verify_file(path, spec)
                else:
                    missing.append(spec)
            if missing:
                # Nothing outside this invocation's private directory is removed.
                with tempfile.TemporaryDirectory(prefix='.ci-japanese-', dir=directory) as temporary:
                    staged = Path(temporary)
                    missing_names = {spec['filename'] for spec in missing}
                    for spec in specs:
                        if spec['filename'] not in missing_names:
                            shutil.copy2(directory / spec['filename'], staged / spec['filename'])
                    acquire_staged(staged, attempts=attempts, started=started,
                                   deadline_seconds=deadline_seconds, report=report, log=log)
                    for spec in missing:
                        destination = directory / spec['filename']
                        try:
                            os.link(staged / spec['filename'], destination, follow_symlinks=False)
                        except FileExistsError:
                            japanese_sources._verify_file(destination, spec)
                    for spec in specs:
                        japanese_sources._verify_file(directory / spec['filename'], spec)
            result = [source_result(directory, spec) for spec in specs]
            report['outcome'] = 'success'
            return result
    except DownloadDeadlineExceeded as error:
        report.update(outcome='deadline', error=error_record(error))
        if report['attempts'] and report['attempts'][-1]['outcome'] == 'running':
            record = report['attempts'][-1]
            record.update(outcome='deadline', elapsed_seconds=round(
                time.monotonic() - started - record['started_elapsed_seconds'], 6))
        raise
    except Exception as error:
        report.update(outcome='failure', error=error_record(error))
        raise
    finally:
        report['elapsed_seconds'] = round(time.monotonic() - started, 6)
        emit(log, {'event': 'acquisition-finish', 'outcome': report['outcome'],
                   'attempts': len(report['attempts']),
                   'elapsed_seconds': report['elapsed_seconds']})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--attempts', type=int, default=MAX_ATTEMPTS)
    parser.add_argument('--deadline-seconds', type=float, default=MAX_DEADLINE_SECONDS)
    args = parser.parse_args(argv)
    report = {}
    try:
        result = download_with_retry(args.directory, attempts=args.attempts,
                                     deadline_seconds=args.deadline_seconds, report=report)
    except (DownloadDeadlineExceeded, Exception) as error:
        print('Japanese source acquisition rejected: ' + json.dumps(error_record(error), sort_keys=True),
              file=sys.stderr)
        return 1
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    finally:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + '\n',
                               encoding='utf-8')


if __name__ == '__main__':
    raise SystemExit(main())
