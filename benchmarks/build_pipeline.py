"""Bound two fresh build processes around a sealed-build readiness message.

Readiness is scheduling authority only. Both final results must independently
pass the caller's verifier before this helper returns any successful pair.
"""
from contextlib import contextmanager
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import time
import uuid


READY_ENV = 'VOCAB_BUILD_PIPELINE_READY'
MAX_READY_BYTES = 32 * 1024
MAX_RESULT_BYTES = 64 * 1024 * 1024
PAIR_TIMEOUT_SECONDS = 1200
POLL_SECONDS = 0.025
STOP_GRACE_SECONDS = 1.0


def require(condition, message):
    if not condition:
        raise ValueError('build pipeline: ' + message)


def _object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'duplicate JSON key')
        result[key] = value
    return result


def _constant(value):
    raise ValueError('build pipeline: non-finite JSON value: ' + value)


def _float(value):
    result = float(value)
    require(math.isfinite(result), 'non-finite JSON number')
    return result


def decode(raw):
    return json.loads(raw, object_pairs_hook=_object, parse_constant=_constant, parse_float=_float)


class ReadyChannel:
    def __init__(self, request):
        require(isinstance(request, dict) and set(request) == {'fd', 'token', 'name'},
                'invalid child readiness request')
        require(type(request['fd']) is int and request['fd'] >= 3
                and isinstance(request['token'], str) and len(request['token']) == 32
                and isinstance(request['name'], str) and request['name'],
                'invalid child readiness identity')
        self.fd, self.token, self.name = request['fd'], request['token'], request['name']
        # Later spawn workers must neither inherit the control channel nor keep
        # its EOF open after this build process has finished its single message.
        os.set_inheritable(self.fd, False)

    def emit(self, data):
        require(self.fd is not None, 'readiness was already sent')
        raw = json.dumps({'schema': 1, 'token': self.token, 'name': self.name,
                          'pid': os.getpid(), 'data': data},
                         allow_nan=False, separators=(',', ':')).encode('utf-8')
        require(len(raw) <= MAX_READY_BYTES, 'readiness message too large')
        with os.fdopen(self.fd, 'wb', closefd=True) as stream:
            self.fd = None
            stream.write(raw)

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


@contextmanager
def child_channel():
    """Consume the private request before any production/audit workers spawn."""
    raw = os.environ.pop(READY_ENV, None)
    channel = ReadyChannel(decode(raw)) if raw is not None else None
    if channel is not None:
        # The parent blocks cancellation only around spawn/registration. A
        # freshly spawned build must not retain that inherited signal mask.
        signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGINT, signal.SIGTERM})
    try:
        yield channel
    finally:
        if channel is not None:
            channel.close()


@dataclass(frozen=True)
class BuildProcess:
    name: str
    command: list
    result: Path
    work: Path


def _start(spec, origin, children):
    # A cancellation delivered after Popen but before registration must never
    # leave an unowned process/session. Block it until the child is registered;
    # synchronous failures inside this window clean up the child locally.
    previous_mask = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT, signal.SIGTERM})
    read_fd = write_fd = None
    process = None
    try:
        read_fd, write_fd = os.pipe()
        token = uuid.uuid4().hex
        environment = {**os.environ, READY_ENV: json.dumps(
            {'fd': write_fd, 'token': token, 'name': spec.name})}
        started = time.monotonic()
        process = subprocess.Popen(spec.command, env=environment, pass_fds=(write_fd,),
                                   start_new_session=True)
        os.set_blocking(read_fd, False)
        children.append({'spec': spec, 'process': process, 'fd': read_fd, 'buffer': bytearray(),
                         'token': token, 'ready': None, 'result': None, 'started': started,
                         'timing': {'pid': process.pid, 'started_seconds': started - origin}})
    except BaseException:
        if process is not None:
            _signal_group({'process': process}, signal.SIGKILL)
            process.wait()
        if read_fd is not None:
            os.close(read_fd)
        raise
    finally:
        if write_fd is not None:
            os.close(write_fd)
        signal.pthread_sigmask(signal.SIG_SETMASK, previous_mask)


def _read_ready(child, origin, verify_ready):
    if child['fd'] is None:
        return
    while True:
        try:
            raw = os.read(child['fd'], MAX_READY_BYTES + 1 - len(child['buffer']))
        except BlockingIOError:
            return
        if raw:
            child['buffer'].extend(raw)
            require(len(child['buffer']) <= MAX_READY_BYTES, 'readiness message too large')
            continue
        os.close(child['fd'])
        child['fd'] = None
        require(child['buffer'], 'child closed readiness channel before sealing')
        message = decode(child['buffer'])
        require(isinstance(message, dict)
                and set(message) == {'schema', 'token', 'name', 'pid', 'data'}
                and type(message['schema']) is int and message['schema'] == 1
                and message['token'] == child['token']
                and message['name'] == child['spec'].name
                and type(message['pid']) is int and message['pid'] == child['process'].pid,
                'readiness belongs to another process or scenario')
        verify_ready(child['spec'].name, message['data'])
        child['ready'] = message['data']
        child['timing']['ready_seconds'] = time.monotonic() - origin
        return


def _signal_group(child, sig):
    try:
        os.killpg(child['process'].pid, sig)
    except ProcessLookupError:
        pass


def _stop(children):
    # Every process has its own session. Signal the whole group, including
    # production pools, audit pools and multiprocessing resource trackers.
    previous = {sig: signal.signal(sig, signal.SIG_IGN)
                for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        for child in children:
            _signal_group(child, signal.SIGTERM)
        deadline = time.monotonic() + STOP_GRACE_SECONDS
        while any(child['process'].poll() is None for child in children) and time.monotonic() < deadline:
            time.sleep(POLL_SECONDS)
        for child in children:
            _signal_group(child, signal.SIGKILL)
        for child in children:
            child['process'].wait()
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def run_pair(specs, *, prepare, verify_ready, accept, timeout=PAIR_TIMEOUT_SECONDS):
    """Run exactly two builds; the second starts only after the first is sealed.

    ``prepare(name)`` performs the existing fault injection immediately before
    launch. ``accept(name, result, readiness)`` must run the complete independent
    result verifier. It returns the accepted result, never a partial proof.
    """
    require(os.name == 'posix', 'process-group supervision requires POSIX')
    require(len(specs) == 2 and len({spec.name for spec in specs}) == 2,
            'exactly two distinct scenarios required')
    require(type(timeout) in (int, float) and math.isfinite(timeout)
            and 0 < timeout <= PAIR_TIMEOUT_SECONDS, 'invalid bounded timeout')
    for spec in specs:
        require(spec.command and not spec.work.exists() and not spec.work.is_symlink()
                and not spec.result.exists() and not spec.result.is_symlink(),
                'scenario work/result path already exists')
    require(len({spec.work.resolve() for spec in specs}) == 2
            and len({spec.result.resolve() for spec in specs}) == 2, 'scenario paths overlap')
    children = []
    origin = time.monotonic()
    deadline = origin + timeout

    def check_deadline():
        if time.monotonic() >= deadline:
            raise TimeoutError('build pipeline exceeded its bounded pair deadline')

    def terminate(signum, _frame):
        raise SystemExit(128 + signum)

    previous_term = signal.signal(signal.SIGTERM, terminate)
    succeeded = False
    try:
        prepare(specs[0].name)
        check_deadline()
        _start(specs[0], origin, children)
        while True:
            check_deadline()
            for child in children:
                _read_ready(child, origin, verify_ready)
                if child['result'] is not None:
                    continue
                status = child['process'].poll()
                if status is None:
                    continue
                if status:
                    raise subprocess.CalledProcessError(status, child['spec'].command)
                # Drain the final pipe bytes if exit raced the nonblocking read.
                _read_ready(child, origin, verify_ready)
                require(child['ready'] is not None, 'successful child never reported a sealed build')
                finished = time.monotonic()
                path = child['spec'].result
                require(path.is_file() and not path.is_symlink()
                        and path.stat().st_size <= MAX_RESULT_BYTES, 'missing or oversized result')
                result = decode(path.read_bytes())
                require(isinstance(result, dict) and 'subprocess_wall_seconds' not in result,
                        'invalid child result')
                result['subprocess_wall_seconds'] = round(finished - child['started'], 3)
                child['result'] = accept(child['spec'].name, result, child['ready'])
                check_deadline()
                require(isinstance(child['result'], dict), 'verifier returned no result')
                child['timing']['completed_seconds'] = finished - origin
            if len(children) == 1 and children[0]['ready'] is not None:
                prepare(specs[1].name)
                check_deadline()
                # Do not start speculative work after an already observed exit.
                status = children[0]['process'].poll()
                if status not in (None, 0):
                    raise subprocess.CalledProcessError(status, specs[0].command)
                _start(specs[1], origin, children)
            if len(children) == 2 and all(child['result'] is not None for child in children):
                break
            time.sleep(min(POLL_SECONDS, max(0, deadline - time.monotonic())))
        check_deadline()
        diagnostic = {'schema': 1, 'mode': 'post-build-audit-overlap',
                      'pair_wall_seconds': round(time.monotonic() - origin, 6),
                      'scenarios': {child['spec'].name:
                                    {key: round(value, 6) if key != 'pid' else value
                                     for key, value in child['timing'].items()}
                                    for child in children}}
        succeeded = True
        return {child['spec'].name: child['result'] for child in children}, diagnostic
    finally:
        try:
            if not succeeded:
                _stop(children)
            for child in children:
                if child['fd'] is not None:
                    os.close(child['fd'])
                child['spec'].result.unlink(missing_ok=True)
        finally:
            signal.signal(signal.SIGTERM, previous_term)
