import unittest

from skills.security.action_policy import (
    Decision,
    assess_action,
    assess_shell_command,
)


class ActionPolicyTests(unittest.TestCase):
    def test_passive_action_is_allowed(self):
        result = assess_action("web_search", "Arch Linux documentation")
        self.assertEqual(result.decision, Decision.ALLOW)

    def test_desktop_action_requires_approval(self):
        result = assess_action("capture_screen")
        self.assertEqual(result.decision, Decision.REQUIRE_APPROVAL)

    def test_source_edit_requires_approval(self):
        result = assess_action("source_edit", "master.py")
        self.assertEqual(result.decision, Decision.REQUIRE_APPROVAL)

    def test_typing_is_blocked_until_destination_window_is_verifiable(self):
        result = assess_action("type_text", "sensitive text")

        self.assertEqual(result.decision, Decision.BLOCK)
        self.assertIn("destination window", result.reason)

    def test_unknown_action_is_blocked(self):
        result = assess_action("run_anything")
        self.assertEqual(result.decision, Decision.BLOCK)

    def test_privilege_escalation_is_blocked(self):
        result = assess_action("privilege_escalation")
        self.assertEqual(result.decision, Decision.BLOCK)

    def test_exact_diagnostic_is_allowed(self):
        result = assess_shell_command("uname")
        self.assertEqual(result.decision, Decision.ALLOW)

    def test_approved_diagnostic_flags_are_allowed(self):
        result = assess_shell_command("df -h")
        self.assertEqual(result.decision, Decision.ALLOW)

    def test_file_read_is_not_automatically_allowed(self):
        result = assess_shell_command("cat ~/.ssh/id_ed25519")
        self.assertEqual(result.decision, Decision.REQUIRE_APPROVAL)

    def test_package_install_requires_approval(self):
        result = assess_shell_command("pacman -S dolphin")
        self.assertEqual(result.decision, Decision.REQUIRE_APPROVAL)

    def test_path_qualified_diagnostic_requires_approval(self):
        result = assess_shell_command("/usr/bin/uname")
        self.assertEqual(result.decision, Decision.REQUIRE_APPROVAL)

    def test_privilege_command_is_blocked(self):
        result = assess_shell_command("sudo pacman -Syu")
        self.assertEqual(result.decision, Decision.BLOCK)

    def test_destructive_command_is_blocked(self):
        result = assess_shell_command("rm -rf /")
        self.assertEqual(result.decision, Decision.BLOCK)

    def test_shell_chaining_is_blocked(self):
        result = assess_shell_command("uname -a; rm -rf /")
        self.assertEqual(result.decision, Decision.BLOCK)

    def test_command_substitution_is_blocked(self):
        result = assess_shell_command("echo $(whoami)")
        self.assertEqual(result.decision, Decision.BLOCK)

    def test_multiline_command_is_blocked(self):
        result = assess_shell_command("uname\nwhoami")
        self.assertEqual(result.decision, Decision.BLOCK)

    def test_empty_command_is_blocked(self):
        result = assess_shell_command(" ")
        self.assertEqual(result.decision, Decision.BLOCK)


if __name__ == "__main__":
    unittest.main()
