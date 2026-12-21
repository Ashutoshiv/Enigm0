
import unittest

from master import _build_chat_messages


class ChatHistoryTests(unittest.TestCase):

    def test_sessions_do_not_share_history(self):
        session_a = [
            "User: Hello from A",
            "JARVIS: Hello A",
        ]
        session_b = [
            "User: Hello from B",
            "JARVIS: Hello B",
        ]

        messages_a = _build_chat_messages(
            "Next question A",
            session_a,
            "System prompt",
        )
        messages_b = _build_chat_messages(
            "Next question B",
            session_b,
            "System prompt",
        )

        content_a = str(messages_a)
        content_b = str(messages_b)

        self.assertIn("Hello from A", content_a)
        self.assertNotIn("Hello from B", content_a)

        self.assertIn("Hello from B", content_b)
        self.assertNotIn("Hello from A", content_b)

    def test_current_user_message_is_not_duplicated(self):
        history = [
            "User: Previous question",
            "JARVIS: Previous answer",
            "User: Current question",
        ]

        messages = _build_chat_messages(
            "Current question",
            history,
            "System prompt",
        )

        user_messages = [
            message["content"]
            for message in messages
            if message["role"] == "user"
        ]

        self.assertEqual(
            user_messages.count("Current question"),
            1,
        )

    def test_history_is_limited_to_last_ten_entries(self):
        history = [
            f"User: Message {index}"
            for index in range(15)
        ]

        messages = _build_chat_messages(
            "Current question",
            history,
            "System prompt",
        )

        user_messages = [
            message["content"]
            for message in messages
            if message["role"] == "user"
        ]

        self.assertNotIn("Message 0", user_messages)
        self.assertNotIn("Message 4", user_messages)
        self.assertIn("Message 5", user_messages)
        self.assertIn("Message 14", user_messages)

    def test_assistant_response_is_preserved(self):
        history = [
            "User: Hello",
            "JARVIS: Welcome back",
        ]

        messages = _build_chat_messages(
            "How are you?",
            history,
            "System prompt",
        )

        self.assertIn(
            {"role": "assistant", "content": "Welcome back"},
            messages,
        )


if __name__ == "__main__":
    unittest.main()
