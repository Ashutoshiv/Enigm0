import sys
import importlib
import types
import unittest
from unittest.mock import Mock, patch

# Stub desktop dependencies so tests do not require a real desktop.
pygetwindow_stub = types.ModuleType("pygetwindow")
pygetwindow_stub.getActiveWindow = Mock(return_value=None)

pyperclip_stub = types.ModuleType("pyperclip")
pyperclip_stub.paste = Mock(return_value="")

with patch.dict(
    sys.modules,
    {
        "pygetwindow": pygetwindow_stub,
        "pyperclip": pyperclip_stub,
    },
):
    omni_logger_module = importlib.import_module("senses.omni_logger")

OmniLogger = omni_logger_module.OmniLogger

class OmniLoggerTests(unittest.TestCase):

    def test_logger_is_disabled_by_default(self):
        logger = OmniLogger()

        with patch.object(omni_logger_module.threading, "Thread") as thread_factory:
            logger.start()

        thread_factory.assert_not_called()
        self.assertFalse(logger.is_logging)
        self.assertIsNone(logger._thread)

    def test_repeated_start_does_not_create_duplicate_worker(self):
        logger = OmniLogger(enabled=True)
        fake_thread = Mock()
        fake_thread.is_alive.return_value = True

        with patch.object(
            omni_logger_module.threading,
            "Thread",
            return_value=fake_thread,
        ) as thread_factory:
            logger.start()
            logger.start()

        thread_factory.assert_called_once()
        fake_thread.start.assert_called_once()
        self.assertIs(logger._thread, fake_thread)

    def test_successful_stop_joins_worker_and_clears_reference(self):
        logger = OmniLogger(enabled=True)
        fake_thread = Mock()
        fake_thread.is_alive.side_effect = [True, False]

        logger._thread = fake_thread
        logger.is_logging = True

        result = logger.stop()

        self.assertTrue(result)
        fake_thread.join.assert_called_once_with(timeout=3)
        self.assertFalse(logger.is_logging)
        self.assertTrue(logger._stop_event.is_set())
        self.assertIsNone(logger._thread)

    def test_stop_timeout_retains_worker_reference(self):
        logger = OmniLogger(enabled=True)
        fake_thread = Mock()
        fake_thread.is_alive.side_effect = [True, True]

        logger._thread = fake_thread
        logger.is_logging = True

        with self.assertRaises(TimeoutError):
            logger.stop()

        fake_thread.join.assert_called_once_with(timeout=3)
        self.assertFalse(logger.is_logging)
        self.assertTrue(logger._stop_event.is_set())
        self.assertIs(logger._thread, fake_thread)

    def test_logger_can_restart_after_successful_shutdown(self):
        logger = OmniLogger(enabled=True)

        first_thread = Mock()
        first_thread.is_alive.side_effect = [True, False]

        second_thread = Mock()

        with patch.object(
            omni_logger_module.threading,
            "Thread",
            side_effect=[first_thread, second_thread],
        ) as thread_factory:
            logger.start()
            logger.stop()
            logger.start()

        self.assertEqual(thread_factory.call_count, 2)
        first_thread.start.assert_called_once()
        second_thread.start.assert_called_once()
        self.assertIs(logger._thread, second_thread)
        self.assertTrue(logger.is_logging)
        self.assertFalse(logger._stop_event.is_set())


if __name__ == "__main__":
    unittest.main()