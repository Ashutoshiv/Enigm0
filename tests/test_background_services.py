
import unittest
from unittest.mock import Mock

from skills.security.background_services import stop_background_services


class BackgroundServiceShutdownTests(unittest.TestCase):
    def setUp(self):
        self.telegram = Mock()
        self.logger = Mock()

    def test_both_services_stop(self):
        errors = stop_background_services(self.telegram, self.logger)

        self.telegram.stop.assert_called_once()
        self.logger.stop.assert_called_once()
        self.assertEqual(errors, {})

    def test_telegram_failure_does_not_prevent_logger_shutdown(self):
        self.telegram.stop.side_effect = RuntimeError("Telegram failed")

        errors = stop_background_services(self.telegram, self.logger)

        self.telegram.stop.assert_called_once()
        self.logger.stop.assert_called_once()
        self.assertIn("telegram", errors)

    def test_logger_failure_does_not_prevent_telegram_shutdown(self):
        self.logger.stop.side_effect = RuntimeError("Logger failed")

        errors = stop_background_services(self.telegram, self.logger)

        self.telegram.stop.assert_called_once()
        self.logger.stop.assert_called_once()
        self.assertIn("omni_logger", errors)

    def test_both_failures_are_reported(self):
        self.telegram.stop.side_effect = RuntimeError("Telegram failed")
        self.logger.stop.side_effect = RuntimeError("Logger failed")

        errors = stop_background_services(self.telegram, self.logger)

        self.assertEqual(set(errors), {"telegram", "omni_logger"})

    def test_missing_services_are_safe(self):
        errors = stop_background_services()

        self.assertEqual(errors, {})
