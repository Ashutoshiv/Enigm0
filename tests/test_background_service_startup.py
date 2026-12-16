
import os
import sys
import types
import unittest
from unittest.mock import Mock, patch

# Keep tests independent of the optional python-dotenv dependency.
dotenv_stub = types.ModuleType("dotenv")
dotenv_stub.load_dotenv = lambda *args, **kwargs: False

with patch.dict(sys.modules, {"dotenv": dotenv_stub}):
    import master


class BackgroundServiceStartupTests(unittest.TestCase):
    def setUp(self):
        master._telegram_bridge = None

    def test_telegram_is_disabled_when_opt_in_is_unset(self):
        with (
            patch.dict(os.environ, {}, clear=True),
            patch.object(master, "get_omni_logger", return_value=None),
            patch("builtins.print"),
        ):
            master.start_background_services()

        self.assertIsNone(master._telegram_bridge)

    def test_telegram_is_disabled_when_opt_in_is_false(self):
        with (
            patch.dict(
                os.environ,
                {"ENIGM0_ENABLE_TELEGRAM": "false"},
                clear=True,
            ),
            patch.object(master, "get_omni_logger", return_value=None),
            patch("builtins.print"),
        ):
            master.start_background_services()

        self.assertIsNone(master._telegram_bridge)

    def test_missing_bot_token_prevents_telegram_startup(self):
        with (
            patch.dict(
                os.environ,
                {"ENIGM0_ENABLE_TELEGRAM": "true"},
                clear=True,
            ),
            patch.object(master, "get_omni_logger", return_value=None),
            patch.object(master, "TELEGRAM_BOT_TOKEN", None),
            patch.object(master, "TELEGRAM_ALLOWED_CHAT_ID", "123456"),
            patch.object(master, "TELEGRAM_ALLOWED_USER_ID", "123456"),
            patch("builtins.print"),
        ):
            master.start_background_services()

        self.assertIsNone(master._telegram_bridge)

    def test_missing_authorized_chat_id_prevents_telegram_startup(self):
        with (
            patch.dict(
                os.environ,
                {"ENIGM0_ENABLE_TELEGRAM": "true"},
                clear=True,
            ),
            patch.object(master, "get_omni_logger", return_value=None),
            patch.object(master, "TELEGRAM_BOT_TOKEN", "test-token"),
            patch.object(master, "TELEGRAM_ALLOWED_CHAT_ID", ""),
            patch.object(master, "TELEGRAM_ALLOWED_USER_ID", "123456"),
            patch("builtins.print"),
        ):
            master.start_background_services()

        self.assertIsNone(master._telegram_bridge)

    def test_missing_authorized_user_id_prevents_telegram_startup(self):
        with (
            patch.dict(
                os.environ,
                {"ENIGM0_ENABLE_TELEGRAM": "true"},
                clear=True,
            ),
            patch.object(master, "get_omni_logger", return_value=None),
            patch.object(master, "TELEGRAM_BOT_TOKEN", "test-token"),
            patch.object(master, "TELEGRAM_ALLOWED_CHAT_ID", "123456"),
            patch.object(master, "TELEGRAM_ALLOWED_USER_ID", ""),
            patch("builtins.print"),
        ):
            master.start_background_services()

        self.assertIsNone(master._telegram_bridge)

    def test_telegram_starts_only_when_explicitly_enabled(self):
        fake_bridge = Mock()

        fake_module = types.ModuleType("senses.mobile_bridge")
        fake_module.TelegramBridge = Mock(return_value=fake_bridge)

        with (
            patch.dict(
                os.environ,
                {"ENIGM0_ENABLE_TELEGRAM": "true"},
                clear=True,
            ),
            patch.object(master, "get_omni_logger", return_value=None),
            patch.object(master, "TELEGRAM_BOT_TOKEN", "test-token"),
            patch.object(master, "TELEGRAM_ALLOWED_CHAT_ID", "123456"),
            patch.object(master, "TELEGRAM_ALLOWED_USER_ID", "123456"),
            patch.dict(sys.modules, {"senses.mobile_bridge": fake_module}),
        ):
            master.start_background_services()

        fake_module.TelegramBridge.assert_called_once()
        fake_bridge.run_in_background.assert_called_once()
        self.assertIs(master._telegram_bridge, fake_bridge)

    def test_repeated_startup_reuses_existing_telegram_bridge(self):
        existing_bridge = Mock()
        master._telegram_bridge = existing_bridge

        fake_module = types.ModuleType("senses.mobile_bridge")
        fake_module.TelegramBridge = Mock()

        with (
            patch.dict(
                os.environ,
                {"ENIGM0_ENABLE_TELEGRAM": "true"},
                clear=True,
            ),
            patch.object(master, "get_omni_logger", return_value=None),
            patch.object(master, "TELEGRAM_BOT_TOKEN", "test-token"),
            patch.object(master, "TELEGRAM_ALLOWED_CHAT_ID", "123456"),
            patch.object(master, "TELEGRAM_ALLOWED_USER_ID", "123456"),
            patch.dict(sys.modules, {"senses.mobile_bridge": fake_module}),
        ):
            master.start_background_services()
            master.start_background_services()

        fake_module.TelegramBridge.assert_not_called()
        self.assertEqual(existing_bridge.run_in_background.call_count, 2)
        self.assertIs(master._telegram_bridge, existing_bridge)


    def test_failed_telegram_shutdown_retains_service_reference(self):
        fake_bridge = Mock()
        fake_bridge.stop.side_effect = RuntimeError("shutdown timed out")
        master._telegram_bridge = fake_bridge

        with patch.object(master, "_omni_logger", None):
            errors = master.stop_background_services()

        fake_bridge.stop.assert_called_once()
        self.assertIn("telegram", errors)
        self.assertIs(master._telegram_bridge, fake_bridge)

    def test_successful_telegram_shutdown_clears_service_reference(self):
        fake_bridge = Mock()
        master._telegram_bridge = fake_bridge

        with patch.object(master, "_omni_logger", None):
            errors = master.stop_background_services()

        fake_bridge.stop.assert_called_once()
        self.assertEqual(errors, {})
        self.assertIsNone(master._telegram_bridge)


if __name__ == "__main__":
    unittest.main()
