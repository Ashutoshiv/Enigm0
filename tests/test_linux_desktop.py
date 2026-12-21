import os
import tempfile
import unittest
from unittest.mock import Mock

from skills.security.approval import ApprovalGate
from skills.linux.desktop import LaunchStatus, LinuxDesktopAdapter


class ApprovalGateTests(unittest.TestCase):
    def test_ticket_requires_explicit_approval(self):
        gate = ApprovalGate()
        ticket = gate.request("launch_app", "browser:/usr/bin/firefox")
        self.assertFalse(gate.consume(ticket.ticket_id, "launch_app", "browser:/usr/bin/firefox"))

    def test_approval_is_one_time_and_resource_bound(self):
        gate = ApprovalGate()
        ticket = gate.request("launch_app", "browser:/usr/bin/firefox")
        self.assertTrue(gate.approve(ticket.ticket_id))
        self.assertFalse(gate.consume(ticket.ticket_id, "launch_app", "files:/usr/bin/dolphin"))
        self.assertFalse(gate.consume(ticket.ticket_id, "launch_app", "browser:/usr/bin/firefox"))

    def test_approved_ticket_is_consumed_once(self):
        gate = ApprovalGate()
        ticket = gate.request("launch_app", "browser:/usr/bin/firefox")
        self.assertTrue(gate.approve(ticket.ticket_id))
        self.assertTrue(gate.consume(ticket.ticket_id, "launch_app", "browser:/usr/bin/firefox"))
        self.assertFalse(gate.consume(ticket.ticket_id, "launch_app", "browser:/usr/bin/firefox"))

    def test_rejected_ticket_cannot_be_consumed(self):
        gate = ApprovalGate()
        ticket = gate.request("launch_app", "browser:/usr/bin/firefox")
        self.assertTrue(gate.reject(ticket.ticket_id))
        self.assertFalse(gate.approve(ticket.ticket_id))

    def test_invalid_ttl_is_rejected(self):
        with self.assertRaises(ValueError):
            ApprovalGate(default_ttl_seconds=0)


class LinuxDesktopAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.executable = os.path.join(self.temp_dir.name, "firefox")
        with open(self.executable, "w", encoding="utf-8") as file:
            file.write("#!/bin/sh\nexit 0\n")
        os.chmod(self.executable, 0o755)
        self.popen = Mock(return_value=Mock(pid=4321))
        self.gate = ApprovalGate()
        self.adapter = LinuxDesktopAdapter(
            approval_gate=self.gate,
            app_map={"browser": "firefox"},
            which=lambda _binary: self.executable,
            popen=self.popen,
        )

    def test_launch_request_only_returns_preview(self):
        preview = self.adapter.request_launch("browser")
        self.assertEqual(preview.status, LaunchStatus.APPROVAL_REQUIRED)
        self.assertIsNotNone(preview.ticket)
        self.popen.assert_not_called()

    def test_unknown_application_is_blocked(self):
        preview = self.adapter.request_launch("random-app")
        self.assertEqual(preview.status, LaunchStatus.BLOCKED)
        self.assertIsNone(preview.ticket)

    def test_missing_binary_is_unavailable(self):
        adapter = LinuxDesktopAdapter(
            approval_gate=self.gate,
            app_map={"browser": "firefox"},
            which=lambda _binary: None,
            popen=self.popen,
        )
        result = adapter.request_launch("browser")
        self.assertEqual(result.status, LaunchStatus.UNAVAILABLE)
        self.popen.assert_not_called()

    def test_launch_requires_approval(self):
        preview = self.adapter.request_launch("browser")
        result = self.adapter.launch_application("browser", preview.ticket.ticket_id)
        self.assertEqual(result.status, LaunchStatus.APPROVAL_REQUIRED)
        self.popen.assert_not_called()

    def test_approved_launch_uses_argv_without_shell(self):
        preview = self.adapter.request_launch("browser")
        self.assertTrue(self.adapter.approve_launch(preview.ticket.ticket_id))
        result = self.adapter.launch_application("browser", preview.ticket.ticket_id)
        self.assertEqual(result.status, LaunchStatus.STARTED)
        self.assertEqual(result.pid, 4321)
        args, kwargs = self.popen.call_args
        self.assertEqual(args[0], [self.executable])
        self.assertNotIn("shell", kwargs)
        self.assertTrue(kwargs["close_fds"])
        self.assertTrue(kwargs["start_new_session"])


    def test_url_launch_requires_exact_approval(self):
        url = "https://example.com/path?q=1"
        preview = self.adapter.request_open_url(url)
        self.assertEqual(preview.status, LaunchStatus.APPROVAL_REQUIRED)
        self.popen.assert_not_called()

        result = self.adapter.launch_url(url, preview.ticket.ticket_id)
        self.assertEqual(result.status, LaunchStatus.APPROVAL_REQUIRED)
        self.popen.assert_not_called()

        # A failed consume attempt is intentionally one-use; request a fresh ticket.
        preview = self.adapter.request_open_url(url)
        self.assertTrue(self.gate.approve(preview.ticket.ticket_id))
        result = self.adapter.launch_url(url, preview.ticket.ticket_id)
        self.assertEqual(result.status, LaunchStatus.STARTED)
        args, kwargs = self.popen.call_args
        self.assertEqual(args[0], [self.executable, url])
        self.assertNotIn("shell", kwargs)

    def test_url_with_embedded_credentials_is_blocked(self):
        preview = self.adapter.request_open_url("https://user:password@example.com")
        self.assertEqual(preview.status, LaunchStatus.BLOCKED)
        self.assertIsNone(preview.ticket)
        self.popen.assert_not_called()

    def test_approval_cannot_be_replayed(self):
        preview = self.adapter.request_launch("browser")
        self.adapter.approve_launch(preview.ticket.ticket_id)
        first = self.adapter.launch_application("browser", preview.ticket.ticket_id)
        second = self.adapter.launch_application("browser", preview.ticket.ticket_id)
        self.assertEqual(first.status, LaunchStatus.STARTED)
        self.assertEqual(second.status, LaunchStatus.APPROVAL_REQUIRED)
        self.assertEqual(self.popen.call_count, 1)


if __name__ == "__main__":
    unittest.main()
