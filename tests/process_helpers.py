"""Bounded cleanup for test servers after their process has been reaped."""
from contextlib import contextmanager
import tempfile
import time


@contextmanager
def server_directory():
    directory=tempfile.TemporaryDirectory(prefix='unincognito-http-test-')
    try:
        yield directory.name
    finally:
        # Windows may briefly retain a file handle after process termination.
        # Retry only the known, test-owned directory; persistent locks fail.
        deadline=time.monotonic()+2
        while True:
            try:
                directory.cleanup()
                break
            except PermissionError:
                if time.monotonic()>=deadline:raise
                time.sleep(.05)
