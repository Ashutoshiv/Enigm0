"""Small, shell-free Linux application launcher for ENIGM0.

Only fixed application identifiers are accepted. A launch request first creates
an exact, expiring approval ticket; launch_application() refuses to start the
process unless the trusted UI/API layer has approved that ticket.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Callable, Mapping
from urllib.parse import urlsplit

from skills.security.approval import ApprovalGate, ApprovalTicket


class LaunchStatus(str, Enum):
    APPROVAL_REQUIRED = "approval_required"
    STARTED = "started"
    BLOCKED = "blocked"
    UNAVAILABLE = "unavailable"
    ERROR = "error"


@dataclass(frozen=True)
class LaunchPreview:
    status: LaunchStatus
    app_id: str
    executable: str | None
    ticket: ApprovalTicket | None
    message: str


@dataclass(frozen=True)
class LaunchResult:
    status: LaunchStatus
    app_id: str
    pid: int | None
    message: str


class LinuxDesktopAdapter:
    """Launch a handful of configured Linux desktop applications safely."""

    DEFAULT_APPS: Mapping[str, str] = {
        "browser": "firefox",
        "files": "dolphin",
        "terminal": "ghostty",
        "editor": "code",
    }

    def __init__(
        self,
        approval_gate: ApprovalGate,
        app_map: Mapping[str, str] | None = None,
        which: Callable[[str], str | None] = shutil.which,
        popen: Callable[..., object] = subprocess.Popen,
    ) -> None:
        self.approval_gate = approval_gate
        self.app_map = dict(app_map or self.DEFAULT_APPS)
        self._which = which
        self._popen = popen

    @staticmethod
    def _is_linux() -> bool:
        return sys.platform.startswith("linux")

    def _resolve(self, app_id: str) -> str | None:
        binary = self.app_map.get(app_id)
        if not binary or not self._is_linux():
            return None

        candidate = self._which(binary)
        if not candidate:
            return None

        try:
            resolved = str(Path(candidate).resolve(strict=True))
        except (OSError, RuntimeError):
            return None

        if not os.path.isfile(resolved) or not os.access(resolved, os.X_OK):
            return None
        return resolved

    def request_launch(self, app_id: str) -> LaunchPreview:
        """Build a preview and approval ticket; never starts an application."""
        if not self._is_linux():
            return LaunchPreview(
                LaunchStatus.UNAVAILABLE, app_id, None, None,
                "The Linux desktop adapter is unavailable on this platform.",
            )

        if app_id not in self.app_map:
            return LaunchPreview(
                LaunchStatus.BLOCKED, app_id, None, None,
                "Application identifier is not in the fixed allowlist.",
            )

        executable = self._resolve(app_id)
        if executable is None:
            return LaunchPreview(
                LaunchStatus.UNAVAILABLE, app_id, None, None,
                f"The configured application for '{app_id}' is not installed or executable.",
            )

        resource = f"{app_id}:{executable}"
        ticket = self.approval_gate.request("launch_app", resource)
        return LaunchPreview(
            LaunchStatus.APPROVAL_REQUIRED,
            app_id,
            executable,
            ticket,
            f"Approval required to launch '{app_id}'.",
        )

    def approve_launch(self, ticket_id: str) -> bool:
        """Called by a trusted API route only after explicit user approval."""
        return self.approval_gate.approve(ticket_id)

    def reject_launch(self, ticket_id: str) -> bool:
        return self.approval_gate.reject(ticket_id)


    @staticmethod
    def _is_safe_web_url(url: str) -> bool:
        if not isinstance(url, str) or not url or len(url) > 2048:
            return False
        if any(ch.isspace() or ord(ch) < 32 for ch in url):
            return False
        try:
            parsed = urlsplit(url)
            hostname = parsed.hostname
            if (
                parsed.scheme not in {"http", "https"}
                or not hostname
                or hostname in {".", ".."}
                or hostname.startswith(".")
                or hostname.endswith(".")
                or len(hostname) > 253
                or parsed.username is not None
                or parsed.password is not None
            ):
                return False
            return True
        except ValueError:
            return False

    def request_open_url(self, url: str) -> LaunchPreview:
        """Create an approval preview for opening one exact HTTP(S) URL."""
        if not self._is_linux():
            return LaunchPreview(
                LaunchStatus.UNAVAILABLE, "browser", None, None,
                "The Linux desktop adapter is unavailable on this platform.",
            )
        if not self._is_safe_web_url(url):
            return LaunchPreview(
                LaunchStatus.BLOCKED, "browser", None, None,
                "Only valid HTTP(S) URLs without embedded credentials are allowed.",
            )
        executable = self._resolve("browser")
        if executable is None:
            return LaunchPreview(
                LaunchStatus.UNAVAILABLE, "browser", None, None,
                "The configured browser is not installed or executable.",
            )
        ticket = self.approval_gate.request("open_url", f"url:{url}")
        return LaunchPreview(
            LaunchStatus.APPROVAL_REQUIRED, "browser", executable, ticket,
            "Approval required to open the exact URL.",
        )

    def launch_url(self, url: str, ticket_id: str) -> LaunchResult:
        """Open one validated HTTP(S) URL after consuming its exact approval."""
        if not self._is_linux():
            return LaunchResult(
                LaunchStatus.UNAVAILABLE, "browser", None,
                "The Linux desktop adapter is unavailable on this platform.",
            )
        if not self._is_safe_web_url(url):
            return LaunchResult(
                LaunchStatus.BLOCKED, "browser", None,
                "Only valid HTTP(S) URLs without embedded credentials are allowed.",
            )
        executable = self._resolve("browser")
        if executable is None:
            return LaunchResult(
                LaunchStatus.UNAVAILABLE, "browser", None,
                "The configured browser is not installed or executable.",
            )
        if not self.approval_gate.consume(ticket_id, "open_url", f"url:{url}"):
            return LaunchResult(
                LaunchStatus.APPROVAL_REQUIRED, "browser", None,
                "A valid, unexpired, matching, unused approval is required.",
            )
        try:
            process = self._popen(
                [executable, url],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                start_new_session=True,
            )
        except OSError as exc:
            return LaunchResult(
                LaunchStatus.ERROR, "browser", None,
                f"Browser launch failed: {exc}",
            )
        return LaunchResult(
            LaunchStatus.STARTED, "browser", getattr(process, "pid", None),
            "Browser launch request sent.",
        )

    def launch_application(self, app_id: str, ticket_id: str) -> LaunchResult:
        """Start an allowlisted application after consuming an exact approval."""
        if not self._is_linux():
            return LaunchResult(
                LaunchStatus.UNAVAILABLE, app_id, None,
                "The Linux desktop adapter is unavailable on this platform.",
            )

        if app_id not in self.app_map:
            return LaunchResult(
                LaunchStatus.BLOCKED, app_id, None,
                "Application identifier is not in the fixed allowlist.",
            )

        executable = self._resolve(app_id)
        if executable is None:
            return LaunchResult(
                LaunchStatus.UNAVAILABLE, app_id, None,
                f"The configured application for '{app_id}' is not installed or executable.",
            )

        resource = f"{app_id}:{executable}"
        if not self.approval_gate.consume(ticket_id, "launch_app", resource):
            return LaunchResult(
                LaunchStatus.APPROVAL_REQUIRED, app_id, None,
                "A valid, unexpired, matching, unused approval is required.",
            )

        try:
            process = self._popen(
                [executable],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                start_new_session=True,
            )
        except OSError as exc:
            return LaunchResult(
                LaunchStatus.ERROR, app_id, None,
                f"Application launch failed: {exc}",
            )

        return LaunchResult(
            LaunchStatus.STARTED,
            app_id,
            getattr(process, "pid", None),
            f"Launch request sent for '{app_id}'.",
        )
