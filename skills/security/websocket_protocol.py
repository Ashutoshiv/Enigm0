"""Validation helpers for ENIGM0's WebSocket message protocol."""

import json

MAX_MESSAGE_SIZE = 16 * 1024  # 16 KiB


def parse_websocket_message(data: str) -> tuple[str | None, str | None]:
    """Return (message, error), rejecting malformed or invalid payloads."""
    if len(data.encode("utf-8")) > MAX_MESSAGE_SIZE:
        return None, "Message is too large."

    try:
        payload = json.loads(data)
    except (json.JSONDecodeError, RecursionError):
        return None, "Invalid message format. Expected JSON."

    if not isinstance(payload, dict):
        return None, "Invalid message format. Expected a JSON object."

    user_msg = payload.get("message", "")

    if not isinstance(user_msg, str) or not user_msg.strip():
        return None, "Please provide a non-empty message."

    return user_msg.strip(), None
    def test_deeply_nested_json_is_rejected(self):
        data = "[" * 1500 + "]" * 1500

        message, error = parse_websocket_message(data)

        self.assertIsNone(message)
        self.assertEqual(
            error,
            "Invalid message format. Expected JSON.",
        )