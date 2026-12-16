"""Conservative policy decisions for ENIGM0 tool actions.

This module only classifies requests. It never runs commands, opens applications,
reads files, captures the screen, or modifies the system.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass
from enum import Enum


class Decision(str, Enum):
    ALLOW = "allow"
    REQUIRE_APPROVAL = "require_approval"
    BLOCK = "block"


@dataclass(frozen=True)
class PolicyResult:
    decision: Decision
    reason: str
    action: str


# These actions have no external side effects when implemented as intended.
_PASSIVE_ACTIONS = {
    "chat",
    "web_search",
    "weather",
    "read_memory",
    "read_cyber_intel",
    "read_cve",
    "market_data",
}

# These operations may be legitimate, but must be previewed and approved.
_APPROVAL_ACTIONS = {
    "remember",
    "open_app",
    "open_url",
    "capture_screen",
    "shell",
    "file_write",
    "file_delete",
    "install_package",
    "system_change",
    "network_change",
    "remote_message",
    "clipboard_read",
    "window_monitoring",
    "source_edit",
    "agent_task",
}

# The policy deliberately fails closed for unknown or explicitly dangerous actions.
_BLOCKED_ACTIONS = {
    "credential_dump",
    "type_text",
    "disable_security",
    "privilege_escalation",
    "arbitrary_code_execution",
    "agent_task",
    "unrestricted_self_edit",
}


# Exact, no-argument diagnostics suitable for automatic execution in a future
# tightly scoped diagnostic adapter. The adapter must still resolve fixed
# executable paths and enforce a timeout; this module does not execute them.
_SAFE_DIAGNOSTIC_COMMANDS = {
    "pwd",
    "whoami",
    "hostname",
    "uptime",
    "lscpu",
    "lsblk",
    "free",
    "df",
    "date",
    "uname",
}

_SAFE_DIAGNOSTIC_WITH_FLAGS = {
    "uname": {("-a",), ("-r",), ("-m",), ("-s",)},
    "free": {("-h",), ("-m",), ("-g",)},
    "df": {("-h",), ("-T",), ("-h", "-T")},
}

_BLOCKED_COMMANDS = {
    "sudo", "doas", "su", "pkexec",
    "rm", "rmdir", "shred", "dd",
    "mkfs", "fdisk", "parted", "wipefs",
    "shutdown", "reboot", "poweroff", "halt",
    "userdel", "usermod", "chpasswd",
}

# Shell composition, redirection, command substitution and multiline commands
# are not accepted by the first-generation command interface.
_SHELL_CONTROL = re.compile(r"[;&|<>$\x00\n\r`]")


def assess_action(action: str, target: str = "") -> PolicyResult:
    """Classify an assistant action without performing it."""
    normalized = (action or "").strip().lower().replace("-", "_")
    if not normalized:
        return PolicyResult(Decision.BLOCK, "Missing action.", normalized)

    if normalized == "type_text":
        return PolicyResult(
            Decision.BLOCK,
            "Typing is disabled until ENIGM0 can verify and bind approval "
            "to the destination window.",
            normalized,
        )

    if normalized in _BLOCKED_ACTIONS:
        return PolicyResult(
            Decision.BLOCK,
            "This action is outside ENIGM0's permitted capability set.",
            normalized,
        )

    if normalized in _PASSIVE_ACTIONS:
        return PolicyResult(
            Decision.ALLOW,
            "Passive operation; no desktop or system mutation is requested.",
            normalized,
        )

    if normalized in _APPROVAL_ACTIONS:
        return PolicyResult(
            Decision.REQUIRE_APPROVAL,
            "This operation needs a user-visible preview and explicit approval.",
            normalized,
        )

    return PolicyResult(
        Decision.BLOCK,
        "Unknown actions are denied by default.",
        normalized,
    )


def assess_shell_command(command: str) -> PolicyResult:
    """Conservatively classify one Linux command string; never execute it.

    Only a small set of exact read-only diagnostics are eligible for ALLOW.
    All other syntactically valid commands require approval, while shell
    composition and known high-risk commands are blocked.
    """
    raw = command or ""
    if not raw.strip():
        return PolicyResult(Decision.BLOCK, "Empty command.", "shell")

    if len(raw) > 2000:
        return PolicyResult(Decision.BLOCK, "Command exceeds the length limit.", "shell")

    if _SHELL_CONTROL.search(raw):
        return PolicyResult(
            Decision.BLOCK,
            "Shell operators, redirection, substitutions and multiline commands are not accepted.",
            "shell",
        )

    try:
        parts = shlex.split(raw, posix=True)
    except ValueError:
        return PolicyResult(Decision.BLOCK, "Command has invalid quoting.", "shell")

    if not parts:
        return PolicyResult(Decision.BLOCK, "Empty command.", "shell")

    # Do not allow PATH-qualified binaries to inherit the bare-command allowlist.
    # A future executor must also resolve the executable from a fixed trusted path.
    if "/" in parts[0]:
        return PolicyResult(
            Decision.REQUIRE_APPROVAL,
            "Path-qualified executables are not eligible for automatic execution.",
            "shell",
        )

    executable = parts[0]
    arguments = tuple(parts[1:])

    if executable in _BLOCKED_COMMANDS:
        return PolicyResult(
            Decision.BLOCK,
            f"'{executable}' is blocked in the initial command policy.",
            "shell",
        )

    if executable in _SAFE_DIAGNOSTIC_COMMANDS and not arguments:
        return PolicyResult(
            Decision.ALLOW,
            "Exact read-only diagnostic command is on the initial allowlist.",
            "shell",
        )

    if arguments in _SAFE_DIAGNOSTIC_WITH_FLAGS.get(executable, set()):
        return PolicyResult(
            Decision.ALLOW,
            "Read-only diagnostic command with an approved fixed flag set.",
            "shell",
        )

    return PolicyResult(
        Decision.REQUIRE_APPROVAL,
        "Command is not on the narrow read-only allowlist; show the exact command and require approval.",
        "shell",
    )
