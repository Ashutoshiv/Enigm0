
import importlib
import sys
import threading
import types
import unittest
from unittest.mock import Mock, patch


class FakeTelegramBot:
    def __init__(self, *args, **kwargs):
        self.polling_started = threading.Event()
        self.polling_stopped = threading.Event()
        self.polling_non_stop = None
        self.handlers = []

        self.stop_polling = Mock(
            side_effect=self.polling_stopped.set
        )
        self.stop_bot = Mock()
        self.reply_to = Mock()
        self.send_message = Mock()
        self.send_chat_action = Mock()

    def message_handler(self, func=None, **kwargs):
        def decorator(handler):
            self.handlers.append(handler)
            return handler

        return decorator

    def polling(self, non_stop=False):
        self.polling_non_stop = non_stop
        self.polling_started.set()
        self.polling_stopped.wait(timeout=2)


class TestTelegramBridge(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        fake_telebot = types.ModuleType("telebot")
        fake_telebot.TeleBot = FakeTelegramBot

        with patch.dict(sys.modules, {"telebot": fake_telebot}):
            cls.mobile_bridge = importlib.import_module(
                "senses.mobile_bridge"
            )

    def create_bridge(self, brain_function=None, execute_function=None):
        if brain_function is None:
            brain_function = Mock()

        if execute_function is None:
            execute_function = Mock()

        return self.mobile_bridge.TelegramBridge(
            bot_token="test-token",
            brain_function=brain_function,
            execute_function=execute_function,
            authorized_chat_id="123456",
            authorized_user_id="123456",
        )

    def create_message(self, chat_id, text, chat_type="private", user_id=123456):
        sender = (
            None
            if user_id is None
            else types.SimpleNamespace(id=user_id, is_bot=False)
        )
        return types.SimpleNamespace(
            chat=types.SimpleNamespace(id=chat_id, type=chat_type),
            from_user=sender,
            text=text,
        )

    def test_authorized_chat_id_must_be_numeric(self):
        with self.assertRaises(ValueError):
            self.mobile_bridge.TelegramBridge(
                "test-token", Mock(), Mock(), "not-a-number", "123456"
            )

    def test_missing_authorized_chat_id_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "TELEGRAM_ALLOWED_CHAT_ID"):
            self.mobile_bridge.TelegramBridge(
                "test-token", Mock(), Mock(), None, "123456"
            )

    def test_missing_authorized_user_id_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "TELEGRAM_ALLOWED_USER_ID"):
            self.mobile_bridge.TelegramBridge(
                "test-token", Mock(), Mock(), "123456", None
            )

    def test_authorized_user_id_must_be_numeric_and_positive(self):
        for invalid_id in ("not-a-number", "0", "-123"):
            with self.subTest(invalid_id=invalid_id):
                with self.assertRaises(ValueError):
                    self.mobile_bridge.TelegramBridge(
                        "test-token", Mock(), Mock(), "123456", invalid_id
                    )

    def test_unauthorized_chat_cannot_reach_ai_or_execution(self):
        brain = Mock()
        execute = Mock()
        bridge = self.create_bridge(brain, execute)

        message = self.create_message(
            chat_id=999999,
            text="open terminal",
        )

        handler = bridge.bot.handlers[0]
        handler(message)

        brain.assert_not_called()
        execute.assert_not_called()
        bridge.bot.send_chat_action.assert_not_called()
        bridge.bot.reply_to.assert_not_called()

    def test_group_message_is_rejected_even_from_authorized_user(self):
        brain = Mock()
        execute = Mock()
        bridge = self.create_bridge(brain, execute)
        message = self.create_message(
            chat_id=123456,
            chat_type="group",
            user_id=123456,
            text="open terminal",
        )

        bridge.bot.handlers[0](message)

        brain.assert_not_called()
        execute.assert_not_called()
        bridge.bot.send_chat_action.assert_not_called()
        bridge.bot.reply_to.assert_not_called()

    def test_supergroup_message_is_rejected_even_from_authorized_user(self):
        brain = Mock()
        execute = Mock()
        bridge = self.create_bridge(brain, execute)
        message = self.create_message(
            chat_id=123456,
            chat_type="supergroup",
            user_id=123456,
            text="open terminal",
        )

        bridge.bot.handlers[0](message)

        brain.assert_not_called()
        execute.assert_not_called()

    def test_unauthorized_sender_in_private_chat_is_rejected(self):
        brain = Mock()
        execute = Mock()
        bridge = self.create_bridge(brain, execute)
        message = self.create_message(
            chat_id=123456,
            user_id=999999,
            text="open terminal",
        )

        bridge.bot.handlers[0](message)

        brain.assert_not_called()
        execute.assert_not_called()
        bridge.bot.send_chat_action.assert_not_called()

    def test_missing_sender_identity_is_rejected(self):
        brain = Mock()
        execute = Mock()
        bridge = self.create_bridge(brain, execute)
        message = self.create_message(
            chat_id=123456,
            user_id=None,
            text="open terminal",
        )

        bridge.bot.handlers[0](message)

        brain.assert_not_called()
        execute.assert_not_called()
        bridge.bot.send_chat_action.assert_not_called()

    def test_non_integer_sender_identity_is_rejected(self):
        brain = Mock()
        execute = Mock()
        bridge = self.create_bridge(brain, execute)
        message = self.create_message(
            chat_id=123456,
            user_id="123456",
            text="open terminal",
        )

        bridge.bot.handlers[0](message)

        brain.assert_not_called()
        execute.assert_not_called()

    def test_authorized_chat_reaches_ai_and_receives_reply(self):
        decision = {"action": "chat", "target": "Hello"}
        brain = Mock(return_value=decision)
        execute = Mock(return_value="Hello from ENIGM0")

        bridge = self.create_bridge(brain, execute)

        message = self.create_message(
            chat_id=123456,
            user_id=123456,
            text="hello",
        )

        handler = bridge.bot.handlers[0]
        handler(message)

        brain.assert_called_once_with("hello")
        execute.assert_called_once_with(decision)

        bridge.bot.send_chat_action.assert_called_once_with(
            123456,
            "typing",
        )
        bridge.bot.send_message.assert_called_once_with(
            123456,
            "Hello from ENIGM0",
        )
        bridge.bot.reply_to.assert_not_called()


    def test_start_command_sends_welcome_without_calling_ai(self):
        brain = Mock()
        execute = Mock()
        bridge = self.create_bridge(brain, execute)
        message = self.create_message(
            chat_id=123456,
            user_id=123456,
            text="/start",
        )

        bridge.bot.handlers[0](message)

        brain.assert_not_called()
        execute.assert_not_called()
        bridge.bot.send_message.assert_called_once_with(
            123456,
            "ENIGM0 is online. Your Telegram account is authorized. "
            "Send me a message to talk to your configured AI provider.",
        )
        bridge.bot.reply_to.assert_not_called()
        bridge.bot.send_chat_action.assert_not_called()

    def test_start_command_with_bot_mention_sends_welcome(self):
        bridge = self.create_bridge()
        message = self.create_message(
            chat_id=123456,
            user_id=123456,
            text="/start@Enigm0_bot",
        )

        bridge.bot.handlers[0](message)

        bridge.bot.send_message.assert_called_once()
        bridge.brain_function.assert_not_called()

    def test_help_command_does_not_call_ai(self):
        bridge = self.create_bridge()
        message = self.create_message(
            chat_id=123456,
            user_id=123456,
            text="/help",
        )

        bridge.bot.handlers[0](message)

        bridge.brain_function.assert_not_called()
        bridge.execute_function.assert_not_called()
        bridge.bot.send_message.assert_called_once_with(
            123456,
            "Send a text message to talk to ENIGM0. "
            "Only the configured private Telegram account is authorized.",
        )

    def test_message_delivery_does_not_require_reply_to_source_message(self):
        bridge = self.create_bridge(
            brain_function=Mock(return_value={"action": "chat", "target": "hello"}),
            execute_function=Mock(return_value="hello"),
        )
        message = self.create_message(123456, "hello")

        bridge.bot.handlers[0](message)

        bridge.bot.send_message.assert_called_once_with(123456, "hello")
        bridge.bot.reply_to.assert_not_called()

    def test_typing_indicator_failure_does_not_block_ai_response(self):
        bridge = self.create_bridge(
            brain_function=Mock(return_value={"action": "chat", "target": "hello"}),
            execute_function=Mock(return_value="hello"),
        )
        bridge.bot.send_chat_action.side_effect = RuntimeError("typing unavailable")
        message = self.create_message(123456, "hello")

        bridge.bot.handlers[0](message)

        bridge.brain_function.assert_called_once_with("hello")
        bridge.bot.send_message.assert_called_once_with(123456, "hello")

    def test_ai_processing_failure_sends_standalone_error_message(self):
        bridge = self.create_bridge(
            brain_function=Mock(side_effect=RuntimeError("provider unavailable"))
        )
        message = self.create_message(123456, "hello")

        bridge.bot.handlers[0](message)

        bridge.bot.send_message.assert_called_once_with(
            123456,
            "System error while processing the request.",
        )
        bridge.bot.reply_to.assert_not_called()

    def test_empty_text_message_uses_standalone_message_delivery(self):
        bridge = self.create_bridge()
        message = self.create_message(123456, "")

        bridge.bot.handlers[0](message)

        bridge.brain_function.assert_not_called()
        bridge.bot.send_message.assert_called_once_with(
            123456,
            "Please send a text command.",
        )

    def test_shutdown_timeout_retains_polling_worker_reference(self):
        bridge = self.create_bridge()
        bridge._stop_timeout = 0.05

        fake_thread = Mock()
        fake_thread.is_alive.side_effect = [True, True]
        bridge._thread = fake_thread

        with self.assertRaisesRegex(TimeoutError, "polling worker"):
            bridge.stop()

        fake_thread.join.assert_called_once()
        self.assertGreater(fake_thread.join.call_args.kwargs["timeout"], 0)
        self.assertIs(bridge._thread, fake_thread)
        bridge.bot.stop_bot.assert_not_called()

    def test_shutdown_waits_for_message_handler_pool_and_can_be_retried(self):
        bridge = self.create_bridge()
        bridge._stop_timeout = 0.05
        release_worker = threading.Event()
        shutdown_started = threading.Event()

        def block_worker_pool_shutdown():
            shutdown_started.set()
            release_worker.wait()

        bridge.bot.stop_bot.side_effect = block_worker_pool_shutdown
        bridge.run_in_background()
        self.assertTrue(bridge.bot.polling_started.wait(timeout=1))

        with self.assertRaisesRegex(TimeoutError, "message-handler workers"):
            bridge.stop()

        self.assertTrue(shutdown_started.wait(timeout=1))
        self.assertFalse(bridge._stopped)
        self.assertIsNotNone(bridge._shutdown_thread)

        release_worker.set()
        bridge._shutdown_thread.join(timeout=1)

        self.assertTrue(bridge.stop())
        self.assertTrue(bridge._stopped)
        self.assertIsNone(bridge._thread)
        bridge.bot.stop_bot.assert_called_once()

    def test_stop_fails_closed_when_handler_pool_shutdown_is_unavailable(self):
        bridge = self.create_bridge()
        bridge.bot.stop_bot = None

        with self.assertRaisesRegex(RuntimeError, "cannot be verified"):
            bridge.stop()

        self.assertFalse(bridge._stopped)

    def test_background_bridge_does_not_restart_a_finished_poller(self):
        bridge = self.create_bridge()
        bridge._thread = Mock()
        bridge._thread.is_alive.return_value = False

        with self.assertRaisesRegex(RuntimeError, "has exited"):
            bridge.run_in_background()

    def test_start_listening_does_not_poll_after_stop(self):
        bridge = self.create_bridge()
        bridge._stop_event.set()

        bridge.start_listening()

        self.assertFalse(bridge.bot.polling_started.is_set())

    def test_start_listening_uses_non_stop_polling(self):
        bridge = self.create_bridge()

        bridge.start_listening()

        self.assertTrue(bridge.bot.polling_started.is_set())
        bridge.bot.stop_polling.assert_not_called()
        self.assertTrue(bridge.bot.polling_non_stop)

    def test_background_worker_stops_cleanly(self):
        bridge = self.create_bridge()

        bridge.run_in_background()

        self.assertTrue(
            bridge.bot.polling_started.wait(timeout=1)
        )

        result = bridge.stop()

        self.assertTrue(result)
        bridge.bot.stop_polling.assert_called_once()
        bridge.bot.stop_bot.assert_called_once()
        self.assertTrue(bridge._stopped)
        self.assertIsNone(bridge._thread)

    def test_stop_without_started_worker_is_safe(self):
        bridge = self.create_bridge()

        result = bridge.stop()

        self.assertTrue(result)
        bridge.bot.stop_polling.assert_called_once()
        bridge.bot.stop_bot.assert_called_once()
        self.assertTrue(bridge._stopped)
        self.assertIsNone(bridge._thread)


if __name__ == "__main__":
    unittest.main()