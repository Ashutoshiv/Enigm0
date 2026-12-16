
import asyncio
import unittest
from unittest.mock import patch

from starlette.websockets import WebSocketDisconnect

import api_server


class FakeWebSocket:
    def __init__(self, messages, origin="http://127.0.0.1:5173"):
        self.messages = iter(messages)
        self.headers = {} if origin is None else {"origin": origin}
        self.accepted = False
        self.responses = []
        self.close_info = None

    async def accept(self):
        self.accepted = True

    async def close(self, code=1000, reason=None):
        self.close_info = (code, reason)

    async def receive_text(self):
        try:
            return next(self.messages)
        except StopIteration:
            raise WebSocketDisconnect(code=1000)

    async def send_json(self, data):
        self.responses.append(data)


class TestWebSocketEndpoint(unittest.IsolatedAsyncioTestCase):

    async def test_valid_message_reaches_ai_and_returns_response(self):
        websocket = FakeWebSocket(['{"message": "hello"}'])

        with (
            patch.object(
                api_server.master,
                "ask_local_ai",
                return_value={"action": "chat"},
            ) as ask_ai,
            patch.object(
                api_server.master,
                "execute_command",
                return_value={
                    "status": "success",
                    "message": "Hello from ENIGM0",
                },
            ) as execute,
            patch.object(api_server, "schedule_speech") as schedule_speech,
        ):
            await api_server.websocket_endpoint(websocket)

        self.assertTrue(websocket.accepted)
        ask_ai.assert_called_once()

        self.assertEqual(
            ask_ai.call_args.args[0],
            "hello",
        )

        execute.assert_called_once()

        self.assertEqual(
            execute.call_args.kwargs["origin"],
            "web",
        )
        self.assertTrue(
            execute.call_args.kwargs["include_metadata"]
        )

        self.assertEqual(len(websocket.responses), 1)
        self.assertEqual(
            websocket.responses[0]["role"],
            "jarvis",
        )
        self.assertEqual(
            websocket.responses[0]["text"],
            "Hello from ENIGM0",
        )

        schedule_speech.assert_called_once_with("Hello from ENIGM0")

    async def test_conversation_history_is_preserved_within_connection(self):
        websocket = FakeWebSocket([
            '{"message": "hello"}',
            '{"message": "how are you?"}',
        ])

        history_snapshots = []

        def ask_ai(user_msg, chat_history=None):
            history_snapshots.append(list(chat_history))
            return {
                "action": "chat",
                "target": f"Response to {user_msg}",
            }

        def execute(decision, **kwargs):
            history = kwargs["chat_history"]
            message = decision["target"]
            history.append(f"JARVIS: {message}")

            return {
                "status": "success",
                "message": message,
            }

        with (
            patch.object(
                api_server.master,
                "ask_local_ai",
                side_effect=ask_ai,
            ),
            patch.object(
                api_server.master,
                "execute_command",
                side_effect=execute,
            ),
            patch.object(api_server, "schedule_speech"),
        ):
            await api_server.websocket_endpoint(websocket)

        self.assertEqual(
            history_snapshots,
            [
                ["User: hello"],
                [
                    "User: hello",
                    "JARVIS: Response to hello",
                    "User: how are you?",
                ],
            ],
        )

        self.assertEqual(len(websocket.responses), 2)

    async def test_untrusted_origin_is_rejected(self):
        websocket = FakeWebSocket(
            [],
            origin="https://attacker.example",
        )

        with (
            patch.object(api_server.master, "ask_local_ai") as ask_ai,
            patch.object(api_server.master, "execute_command") as execute,
        ):
            await api_server.websocket_endpoint(websocket)

        self.assertFalse(websocket.accepted)
        self.assertEqual(websocket.close_info[0], 1008)
        ask_ai.assert_not_called()
        execute.assert_not_called()

    async def test_missing_origin_is_rejected(self):
        websocket = FakeWebSocket([], origin=None)

        await api_server.websocket_endpoint(websocket)

        self.assertFalse(websocket.accepted)
        self.assertEqual(websocket.close_info[0], 1008)

    async def test_localhost_origin_is_allowed(self):
        websocket = FakeWebSocket(
            [],
            origin="http://localhost:5173",
        )

        await api_server.websocket_endpoint(websocket)

        self.assertTrue(websocket.accepted)

    async def test_invalid_message_never_reaches_ai(self):
        websocket = FakeWebSocket(['{"message": "   "}'])

        with (
            patch.object(
                api_server.master,
                "ask_local_ai",
            ) as ask_ai,
            patch.object(
                api_server.master,
                "execute_command",
            ) as execute,
        ):
            await api_server.websocket_endpoint(websocket)

        ask_ai.assert_not_called()
        execute.assert_not_called()

        self.assertEqual(len(websocket.responses), 1)
        self.assertEqual(
            websocket.responses[0]["status"],
            "invalid_request",
        )
    async def test_failed_request_does_not_pollute_conversation_history(self):
        websocket = FakeWebSocket([
            '{"message": "first request"}',
            '{"message": "second request"}',
        ])

        history_snapshots = []

        def ask_ai(user_msg, chat_history=None):
            if user_msg == "first request":
                raise RuntimeError("Simulated AI failure")

            history_snapshots.append(list(chat_history))
            return {
                "action": "chat",
                "target": "Second request succeeded",
            }

        def execute(decision, **kwargs):
            message = decision["target"]
            kwargs["chat_history"].append(f"JARVIS: {message}")
            return {
                "status": "success",
                "message": message,
            }

        with (
            patch.object(
                api_server.master,
                "ask_local_ai",
                side_effect=ask_ai,
            ),
            patch.object(
                api_server.master,
                "execute_command",
                side_effect=execute,
            ),
            patch.object(api_server, "schedule_speech"),
        ):
            await api_server.websocket_endpoint(websocket)

        self.assertEqual(
            history_snapshots,
            [["User: second request"]],
        )
        self.assertEqual(len(websocket.responses), 2)
        self.assertEqual(websocket.responses[0]["status"], "error")
        self.assertEqual(
            websocket.responses[1]["text"],
            "Second request succeeded",
        )


if __name__ == "__main__":
    unittest.main()
