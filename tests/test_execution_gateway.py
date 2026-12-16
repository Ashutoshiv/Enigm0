import os
import tempfile
import unittest
from unittest.mock import Mock

from skills.linux.desktop import LaunchStatus, LinuxDesktopAdapter
from skills.security.action_policy import Decision, assess_action
from skills.security.approval import ApprovalGate
from skills.security.execution_gateway import ActionExecutionGateway


class ActionExecutionGatewayTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.gateway = ActionExecutionGateway(
            lambda action, target: self.calls.append((action, target)) or f"ran {action}"
        )

    def _build_desktop_gateway(self):
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)

        executable = os.path.join(temporary_directory.name, "firefox")
        with open(executable, "w", encoding="utf-8") as executable_file:
            executable_file.write("#!/bin/sh\nexit 0\n")
        os.chmod(executable, 0o755)

        popen = Mock(return_value=Mock(pid=4321))
        approval_gate = ApprovalGate()
        desktop = LinuxDesktopAdapter(
            approval_gate=approval_gate,
            app_map={"browser": "firefox"},
            which=lambda _binary: executable,
            popen=popen,
        )
        gateway = ActionExecutionGateway(
            lambda action, target: self.calls.append((action, target)) or f"ran {action}",
            approval_gate=approval_gate,
            desktop_adapter=desktop,
        )
        return gateway, popen, executable

    def test_approved_application_launch_executes_once(self):
        gateway, popen, executable = self._build_desktop_gateway()

        requested = gateway.execute(
            {"action": "open", "target": "firefox"},
            origin="web",
        )
        self.assertEqual(requested.status, "approval_required")
        self.assertEqual(popen.call_count, 0)

        ticket_id = requested.approval["ticket_id"]
        approved = gateway.approve(ticket_id)

        self.assertEqual(approved["status"], LaunchStatus.STARTED.value)
        self.assertEqual(popen.call_count, 1)
        args, kwargs = popen.call_args
        self.assertEqual(args[0], [executable])
        self.assertNotIn("shell", kwargs)
        self.assertEqual(self.calls, [])

        replay = gateway.approve(ticket_id)
        self.assertEqual(replay["status"], "not_found")
        self.assertEqual(popen.call_count, 1)

    def test_approved_url_open_executes_once(self):
        gateway, popen, executable = self._build_desktop_gateway()
        url = "https://example.com/path?q=1"

        requested = gateway.execute(
            {"action": "open", "target": url},
            origin="web",
        )
        self.assertEqual(requested.status, "approval_required")
        self.assertEqual(popen.call_count, 0)

        ticket_id = requested.approval["ticket_id"]
        approved = gateway.approve(ticket_id)

        self.assertEqual(approved["status"], LaunchStatus.STARTED.value)
        self.assertEqual(popen.call_count, 1)
        args, kwargs = popen.call_args
        self.assertEqual(args[0], [executable, url])
        self.assertNotIn("shell", kwargs)
        self.assertEqual(self.calls, [])

        replay = gateway.approve(ticket_id)
        self.assertEqual(replay["status"], "not_found")
        self.assertEqual(popen.call_count, 1)

    def test_passive_chat_executes_without_approval(self):
        result = self.gateway.execute({"action": "chat", "target": "hello"}, "web")
        self.assertEqual(result.status, "completed")
        self.assertEqual(self.calls, [("chat", "hello")])

    def test_weather_api_is_passive(self):
        result = self.gateway.execute(
            {"action": "api", "target": "weather:Patna"}, "web"
        )
        self.assertEqual(result.status, "completed")
        self.assertEqual(self.calls, [("api", "weather:Patna")])

    def test_remember_requires_approval_before_execution(self):
        result = self.gateway.execute(
            {"action": "remember", "target": "I prefer Python"}, "voice"
        )
        self.assertEqual(result.status, "approval_required")
        self.assertEqual(self.calls, [])
        self.assertEqual(len(self.gateway.list_pending()), 1)

    def test_approved_action_executes_once(self):
        result = self.gateway.execute(
            {"action": "remember", "target": "I prefer Python"}, "voice"
        )
        ticket_id = result.approval["ticket_id"]
        approved = self.gateway.approve(ticket_id)
        self.assertEqual(approved["status"], "completed")
        self.assertEqual(self.calls, [("remember", "I prefer Python")])
        replay = self.gateway.approve(ticket_id)
        self.assertEqual(replay["status"], "not_found")
        self.assertEqual(len(self.calls), 1)

    def test_type_action_is_blocked_across_all_execution_origins(self):
        for origin in ("web", "voice", "telegram", "terminal", "internal"):
            with self.subTest(origin=origin):
                result = self.gateway.execute(
                    {"action": "type", "target": "sensitive text"},
                    origin=origin,
                )

                self.assertEqual(result.status, "blocked")
                self.assertIsNone(result.approval)
                self.assertIn("destination window", result.message)
                self.assertEqual(self.gateway.list_pending(), [])

        self.assertEqual(self.calls, [])

    def test_agent_and_self_edit_are_blocked(self):
        for action in ("agent", "evolve"):
            result = self.gateway.execute(
                {"action": action, "target": "run generated code"}
            )
            self.assertEqual(result.status, "blocked")
        self.assertEqual(self.calls, [])

    def test_unknown_action_fails_closed(self):
        result = self.gateway.execute({"action": "unknown", "target": "anything"})
        self.assertEqual(result.status, "blocked")
        self.assertEqual(self.calls, [])

    def test_shell_has_no_registered_executor(self):
        result = self.gateway.execute({"action": "shell", "target": "uname -a"})
        self.assertEqual(result.status, "blocked")
        self.assertEqual(self.calls, [])

    def test_open_rejects_non_url_and_unknown_application(self):
        for target in ("../../etc/passwd", "bad url"):
            result = self.gateway.execute({"action": "open", "target": target})
            self.assertEqual(result.status, "blocked")

    def test_agent_task_policy_is_blocked(self):
        self.assertEqual(assess_action("agent_task").decision, Decision.BLOCK)


if __name__ == "__main__":
    unittest.main()
