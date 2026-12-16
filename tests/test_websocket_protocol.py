"""Tests for ENIGM0's WebSocket message protocol."""

import unittest
from unittest.mock import patch

from skills.security.websocket_protocol import parse_websocket_message


class WebSocketProtocolTests(unittest.TestCase):
    def test_valid_message_is_trimmed(self):
        message, error = parse_websocket_message(
            '{"message": "  hello ENIGM0  "}'
        )

        self.assertEqual(message, "hello ENIGM0")
        self.assertIsNone(error)

    def test_malformed_json_is_rejected(self):
        message, error = parse_websocket_message('{"message":')

        self.assertIsNone(message)
        self.assertEqual(
            error,
            "Invalid message format. Expected JSON.",
        )

    def test_non_object_json_is_rejected(self):
        message, error = parse_websocket_message('["hello"]')

        self.assertIsNone(message)
        self.assertEqual(
            error,
            "Invalid message format. Expected a JSON object.",
        )

    def test_missing_message_is_rejected(self):
        message, error = parse_websocket_message("{}")

        self.assertIsNone(message)
        self.assertEqual(
            error,
            "Please provide a non-empty message.",
        )

    def test_empty_or_whitespace_message_is_rejected(self):
        for payload in (
            '{"message": ""}',
            '{"message": "   "}',
        ):
            with self.subTest(payload=payload):
                message, error = parse_websocket_message(payload)

                self.assertIsNone(message)
                self.assertEqual(
                    error,
                    "Please provide a non-empty message.",
                )

    def test_oversized_message_is_rejected(self):
        payload = '{"message": "' + ("A" * (16 * 1024)) + '"}'
        message, error = parse_websocket_message(payload)

        self.assertIsNone(message)
        self.assertEqual(error, "Message is too large.")

    def test_json_recursion_error_is_rejected(self):
        with patch(
            "skills.security.websocket_protocol.json.loads",
            side_effect=RecursionError,
        ):
            message, error = parse_websocket_message(
                '{"message": "hello"}'
            )

        self.assertIsNone(message)
        self.assertEqual(
            error,
            "Invalid message format. Expected JSON.",
        )


if __name__ == "__main__":
    unittest.main()