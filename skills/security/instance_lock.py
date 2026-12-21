"""Process-level instance lock for Linux.

The lock file is deliberately persistent. The kernel releases the
advisory lock when the owning process exits, so deleting the file
would introduce an inode race with other processes.
"""

import fcntl
import os
import threading
from pathlib import Path


LOCK_FILE = Path(__file__).resolve().parents[2] / "jarvis_bot.lock"


class InstanceAlreadyRunningError(RuntimeError):
    """Raised when another ENIGM0 process owns the instance lock."""


class InstanceLock:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._file = None
        self._guard = threading.Lock()

    @property
    def is_acquired(self) -> bool:
        return self._file is not None

    def acquire(self) -> None:
        with self._guard:
            if self._file is not None:
                return

            self.path.parent.mkdir(parents=True, exist_ok=True)
            handle = self.path.open("a+", encoding="utf-8")

            try:
                fcntl.flock(
                    handle.fileno(),
                    fcntl.LOCK_EX | fcntl.LOCK_NB,
                )
            except BlockingIOError as exc:
                handle.close()
                raise InstanceAlreadyRunningError(
                    "Another ENIGM0 instance already holds the process lock."
                ) from exc
            except Exception:
                handle.close()
                raise

            try:
                handle.seek(0)
                handle.truncate()
                handle.write(f"{os.getpid()}\n")
                handle.flush()
                os.fsync(handle.fileno())
            except Exception:
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                finally:
                    handle.close()
                raise

            self._file = handle

    def release(self) -> None:
        with self._guard:
            handle = self._file
            if handle is None:
                return

            self._file = None
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            finally:
                handle.close()


_instance_lock = InstanceLock(LOCK_FILE)


def acquire_instance_lock() -> None:
    _instance_lock.acquire()


def release_instance_lock() -> None:
    _instance_lock.release()