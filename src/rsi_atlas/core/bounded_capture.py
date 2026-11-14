from contextlib import ExitStack
import os
from pathlib import Path
import selectors
import shutil
import time


class BoundedCapture:
    def __init__(self, directory, limit_bytes=16 * 1024 ** 2, reserve_bytes=0, filenames=None):
        if type(limit_bytes) is not int or limit_bytes <= 0:
            raise ValueError('Positive integer log limit required')
        if type(reserve_bytes) is not int or reserve_bytes < 0:
            raise ValueError('Nonnegative integer log reserve required')
        self.directory = Path(directory)
        self.filenames = dict(filenames) if filenames is not None else {'stdout': 'stdout.log', 'stderr': 'stderr.log'}
        if (set(self.filenames) != {'stdout', 'stderr'} or len(set(self.filenames.values())) != 2
                or any(not isinstance(name, str) or not name or name in {'.', '..'}
                       or '/' in name or '\\' in name for name in self.filenames.values())):
            raise ValueError('Two distinct local log filenames required')
        self.limit_bytes = limit_bytes
        self.reserve_bytes = reserve_bytes
        self.written = {'stdout': 0, 'stderr': 0}
        self.observed = {'stdout': 0, 'stderr': 0}
        self.accounted = {'stdout': 0, 'stderr': 0}
        self.peak_accounted_bytes = 0
        self.preallocated_bytes = 0
        self.preallocation_requested_bytes = 0
        self.stack = ExitStack()
        self.selector = None
        self.files = {}

    def __enter__(self):
        try:
            self.selector = self.stack.enter_context(selectors.DefaultSelector())
            self.files = {name: self.stack.enter_context(
                (self.directory / self.filenames[name]).open('xb', buffering=0))
                for name in self.written}
            block_size = os.statvfs(self.directory).f_frsize or 4096
            capacity = ((self.limit_bytes + block_size - 1) // block_size) * block_size
            self.preallocation_requested_bytes = capacity * len(self.files)
            if shutil.disk_usage(self.directory).free < self.reserve_bytes + self.preallocation_requested_bytes:
                raise RuntimeError('Log disk reserve exhausted before preallocation')
            for stream in self.files.values():
                if shutil.disk_usage(self.directory).free < self.reserve_bytes + capacity:
                    raise RuntimeError('Log disk reserve exhausted before preallocation')
                os.posix_fallocate(stream.fileno(), 0, capacity)
                self.preallocated_bytes += capacity
                self.refresh_accounting()
                if sum(self.accounted.values()) > self.preallocated_bytes:
                    raise RuntimeError('Filesystem log preallocation exceeded reserved capacity')
                if shutil.disk_usage(self.directory).free < self.reserve_bytes:
                    raise RuntimeError('Log disk reserve exhausted during preallocation')
            return self
        except BaseException:
            self.finish()
            raise

    def __exit__(self, *arguments):
        self.finish()

    def refresh_accounting(self):
        for name, stream in self.files.items():
            details = (self.directory / self.filenames[name]).stat() if stream.closed else os.fstat(stream.fileno())
            self.accounted[name] = max(details.st_size, details.st_blocks * 512)
        self.peak_accounted_bytes = max(self.peak_accounted_bytes, sum(self.accounted.values()))

    def finish(self):
        try:
            for name, stream in self.files.items():
                if not stream.closed:
                    os.ftruncate(stream.fileno(), self.written[name])
        finally:
            self.stack.close()
            self.refresh_accounting()

    def attach(self, process):
        for name in self.written:
            stream = getattr(process, name)
            self.stack.callback(stream.close)
            os.set_blocking(stream.fileno(), False)
            self.selector.register(stream, selectors.EVENT_READ, name)

    @property
    def drained(self):
        return not self.selector.get_map()

    def pump(self, timeout=0.2):
        if self.drained:
            time.sleep(timeout)
            return
        for key, _events in self.selector.select(timeout):
            try:
                chunk = os.read(key.fileobj.fileno(), 65536)
            except BlockingIOError:
                continue
            if not chunk:
                self.selector.unregister(key.fileobj)
                continue
            name = key.data
            self.observed[name] += len(chunk)
            if sum(self.written.values()) + len(chunk) > self.limit_bytes:
                raise RuntimeError('Log budget exhausted before write')
            if shutil.disk_usage(self.directory).free < self.reserve_bytes:
                raise RuntimeError('Log disk reserve exhausted before write')
            remaining = memoryview(chunk)
            while remaining:
                written = self.files[name].write(remaining)
                if not written:
                    raise RuntimeError('Log write made no progress')
                self.written[name] += written
                self.refresh_accounting()
                remaining = remaining[written:]

    def receipt(self):
        return {'capture': 'trusted bounded binary pipes', 'limit_bytes': self.limit_bytes,
                'reserve_bytes': self.reserve_bytes, 'written_bytes': dict(self.written),
                'observed_bytes': dict(self.observed),
                'accounted_disk_bytes': dict(self.accounted),
                'peak_accounted_disk_bytes': self.peak_accounted_bytes,
                'preallocated_bytes': self.preallocated_bytes,
                'preallocation_requested_bytes': self.preallocation_requested_bytes,
                'disk_guard': 'both streams explicitly preallocated within a live reserve gate; live free space checked before each in-place write; not an exclusive filesystem quota'}
