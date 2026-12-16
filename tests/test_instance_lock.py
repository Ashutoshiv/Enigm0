import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from skills.security.instance_lock import (
    InstanceAlreadyRunningError,
    InstanceLock,
)


class InstanceLockTests(unittest.TestCase):
    def test_only_one_instance_can_hold_the_lock(self):
        with TemporaryDirectory() as temporary_directory:
            lock_path = Path(temporary_directory) / "jarvis_bot.lock"
            first = InstanceLock(lock_path)
            second = InstanceLock(lock_path)

            first.acquire()
            first.acquire()  # Acquiring twice on the same instance is safe.

            with self.assertRaises(InstanceAlreadyRunningError):
                second.acquire()

            first.release()
            second.acquire()
            second.release()

            # The lock file remains; the kernel lock is what gets released.
            self.assertTrue(lock_path.exists())

    def test_release_without_acquiring_is_safe(self):
        with TemporaryDirectory() as temporary_directory:
            lock = InstanceLock(Path(temporary_directory) / "jarvis_bot.lock")
            lock.release()
            self.assertFalse(lock.is_acquired)


if __name__ == "__main__":
    unittest.main()