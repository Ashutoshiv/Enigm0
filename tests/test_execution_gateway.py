import unittest

from skills.security.action_policy import Decision, assess_action
from skills.security.execution_gateway import ActionExecutionGateway


class ActionExecutionGatewayTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.gateway = ActionExecutionGateway(
            lambda action, target: self.calls.append((action, target)) or f"ran {action}"
        )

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

    def test_rejected_action_never_executes(self):
        result = self.gateway.execute(
            {"action": "type", "target": "sensitive text"}, "web"
        )
        ticket_id = result.approval["ticket_id"]
        rejected = self.gateway.reject(ticket_id)
        self.assertEqual(rejected["status"], "rejected")
        self.assertEqual(self.calls, [])
        self.assertEqual(self.gateway.approve(ticket_id)["status"], "not_found")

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
