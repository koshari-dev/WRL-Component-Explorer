"""Cross-platform exclusive file locking."""

from __future__ import annotations

import errno
import os
import time
from contextlib import contextmanager


@contextmanager
def exclusive_file_lock(lock_file, blocking: bool = True):
    """Lock one file exclusively until the context exits."""

    if os.name == "nt":
        import msvcrt

        # Windows byte-range locking requires a one-byte region.
        lock_file.seek(0, os.SEEK_END)
        if lock_file.tell() == 0:
            lock_file.write("\0")
            lock_file.flush()

        while True:
            lock_file.seek(0)
            try:
                msvcrt.locking(
                    lock_file.fileno(),
                    msvcrt.LK_NBLCK,
                    1,
                )
                break
            except OSError as error:
                if not blocking:
                    raise BlockingIOError(
                        "File is already locked"
                    ) from error

                if error.errno not in (
                    errno.EACCES,
                    errno.EAGAIN,
                    errno.EDEADLK,
                ):
                    raise

                time.sleep(0.05)

        try:
            yield
        finally:
            lock_file.seek(0)
            msvcrt.locking(
                lock_file.fileno(),
                msvcrt.LK_UNLCK,
                1,
            )

    else:
        import fcntl

        flags = fcntl.LOCK_EX
        if not blocking:
            flags |= fcntl.LOCK_NB

        fcntl.flock(lock_file.fileno(), flags)
        try:
            yield
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
