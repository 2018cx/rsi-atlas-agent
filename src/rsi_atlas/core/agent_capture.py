import os
import signal
import subprocess
import time

from .bounded_capture import BoundedCapture
from .errors import StageFailure
from .storage import write_json


def run_captured(command, environment, output, timeout_seconds, reserve_bytes=0):
    started = time.monotonic()
    capture = BoundedCapture(output, limit_bytes=32 * 1024 ** 2, reserve_bytes=reserve_bytes,
                             filenames={'stdout': 'trajectory.jsonl', 'stderr': 'stderr.log'})
    process = None
    group_stopped = False
    failure = None

    def stop_group():
        nonlocal group_stopped
        if process is not None and not group_stopped:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            group_stopped = True

    try:
        with capture, (output / 'prompt.md').open('rb') as prompt_stream:
            process = subprocess.Popen(command, stdin=prompt_stream, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, env=environment, cwd=output,
                                       start_new_session=True, close_fds=True)
            capture.attach(process)
            while True:
                if time.monotonic() - started > timeout_seconds:
                    raise StageFailure('budget_exhausted', 'Codex stage exceeded time budget')
                if process.poll() is not None:
                    stop_group()
                    if capture.drained:
                        break
                capture.pump()
    except BaseException as error:
        failure = error
        raise
    finally:
        try:
            stop_group()
            if process is not None:
                process.wait()
        finally:
            if failure is not None:
                write_json(output / 'receipt.json', {
                    'stage_seconds': time.monotonic() - started,
                    'status': getattr(failure, 'status', 'infrastructure_error'),
                    'error': str(failure) or type(failure).__name__,
                    'worker_started': process is not None, 'log_capture': capture.receipt()})
    return process, capture.receipt()
