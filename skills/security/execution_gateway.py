"""Central fail-closed action gateway for all ENIGM0 execution channels.

The gateway classifies legacy assistant actions, executes passive reads, and
stores exact one-time approval tickets for supported side effects. It does not
execute agent-generated code or permit unrestricted self-modification.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Callable

from skills.linux.desktop import LaunchStatus, LinuxDesktopAdapter
from skills.security.action_policy import Decision, assess_action
from skills.security.approval import ApprovalGate, ApprovalTicket


@dataclass(frozen=True)
class GatewayOutcome:
    status: str
    action: str
    message: str
    approval: dict | None = None

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "action": self.action,
            "message": self.message,
            "approval": self.approval,
        }


@dataclass(frozen=True)
class _PendingAction:
    ticket: ApprovalTicket
    legacy_action: str
    policy_action: str
    target: str
    resource: str
    origin: str
    operation: str
    app_id: str | None = None


class ActionExecutionGateway:
    """Single policy and approval boundary shared by web, voice, and Telegram."""

    APP_ALIASES = {
        "browser": "browser",
        "firefox": "browser",
        "web browser": "browser",
        "files": "files",
        "file manager": "files",
        "dolphin": "files",
        "terminal": "terminal",
        "ghostty": "terminal",
        "editor": "editor",
        "code": "editor",
        "vscode": "editor",
        "visual studio code": "editor",
    }

    def __init__(
        self,
        executor: Callable[[str, str], str],
        approval_gate: ApprovalGate | None = None,
        desktop_adapter: LinuxDesktopAdapter | None = None,
    ) -> None:
        self.approval_gate = approval_gate or ApprovalGate()
        self.desktop = desktop_adapter or LinuxDesktopAdapter(self.approval_gate)
        self._executor = executor
        self._pending: dict[str, _PendingAction] = {}
        self._processing: set[str] = set()
        self._lock = threading.RLock()

    @staticmethod
    def _normalize_url(value: str) -> str | None:
        candidate = value.strip()
        if not candidate or len(candidate) > 2048:
            return None
        if "://" not in candidate:
            host = candidate.split("/", 1)[0]
            if "." not in host or any(ch.isspace() for ch in candidate):
                return None
            candidate = "https://" + candidate
        if not LinuxDesktopAdapter._is_safe_web_url(candidate):
            return None
        return candidate

    @staticmethod
    def _policy_action(action: str, target: str) -> tuple[str, str, str | None]:
        """Return (policy action, operation kind, optional app id)."""
        if action == "chat":
            return "chat", "handler", None
        if action == "cyber":
            return "read_cyber_intel", "handler", None
        if action == "cve":
            return "read_cve", "handler", None
        if action == "api":
            request_type, separator, query = target.partition(":")
            if not separator or not query.strip():
                return "", "handler", None
            mapping = {
                "search": "web_search",
                "weather": "weather",
                "crypto": "market_data",
            }
            return mapping.get(request_type.strip().lower(), ""), "handler", None
        if action == "remember":
            return "remember", "handler", None
        if action == "type":
            return "type_text", "handler", None
        if action == "vision":
            return "capture_screen", "handler", None
        if action == "agent":
            return "agent_task", "handler", None
        if action == "evolve":
            return "unrestricted_self_edit", "handler", None
        if action == "open":
            app_id = ActionExecutionGateway.APP_ALIASES.get(target.strip().lower())
            if app_id:
                return "open_app", "launch_app", app_id
            return "open_url", "open_url", None
        # Do not expose policy-only capabilities until a concrete executor exists.
        return "", "handler", None

    def execute(
        self,
        ai_response: dict | None,
        origin: str = "internal",
    ) -> GatewayOutcome:
        if not isinstance(ai_response, dict):
            return GatewayOutcome("blocked", "", "Invalid assistant action payload.")

        action = str(ai_response.get("action") or "").strip().lower()
        target_value = ai_response.get("target", "")
        target = target_value if isinstance(target_value, str) else str(target_value)
        if len(target) > 10000:
            return GatewayOutcome("blocked", action, "Request target exceeds the 10,000-character safety limit.")

        policy_action, operation, app_id = self._policy_action(action, target)
        if not policy_action:
            return GatewayOutcome(
                "blocked", action, "Unsupported or unimplemented action; denied by default."
            )

        if action == "open" and operation == "open_url":
            normalized_url = self._normalize_url(target)
            if normalized_url is None:
                return GatewayOutcome(
                    "blocked",
                    action,
                    "I can only open a configured application or a valid HTTP(S) website URL.",
                )
            target = normalized_url

        policy = assess_action(policy_action, target)
        if policy.decision is Decision.BLOCK:
            return GatewayOutcome(
                "blocked",
                action,
                f"Blocked by ENIGM0 security policy: {policy.reason}",
            )

        if policy.decision is Decision.ALLOW:
            try:
                message = self._executor(action, target)
            except Exception as exc:
                message = f"Action failed safely: {exc}"
                return GatewayOutcome("error", action, message)
            return GatewayOutcome("completed", action, str(message))

        try:
            if operation == "launch_app":
                preview = self.desktop.request_launch(app_id or "")
            elif operation == "open_url":
                preview = self.desktop.request_open_url(target)
            else:
                if not target.strip():
                    return GatewayOutcome(
                        "blocked", action, "An empty target cannot be submitted for approval."
                    )
                ticket = self.approval_gate.request(policy_action, target)
                preview = None

            if preview is not None:
                if preview.status is not LaunchStatus.APPROVAL_REQUIRED or preview.ticket is None:
                    return GatewayOutcome(
                        "blocked", action, preview.message
                    )
                ticket = preview.ticket
                resource = ticket.resource
            else:
                resource = target

            pending = _PendingAction(
                ticket=ticket,
                legacy_action=action,
                policy_action=policy_action,
                target=target,
                resource=resource,
                origin=(origin or "internal")[:40],
                operation=operation,
                app_id=app_id,
            )
            with self._lock:
                self._pending[ticket.ticket_id] = pending

            warning = None
            if action == "type":
                warning = "This enters text into the currently focused application when approved. Check the focus target before approving."
            elif action == "vision":
                warning = "Approval captures one screenshot on demand and sends it to the configured local Ollama vision endpoint."
            elif action == "remember":
                warning = "Approval writes this text to the configured memory subsystem."

            approval = {
                "ticket_id": ticket.ticket_id,
                "action": action,
                "policy_action": policy_action,
                "target": target,
                "origin": pending.origin,
                "expires_at": ticket.expires_at,
                "warning": warning,
            }
            return GatewayOutcome(
                "approval_required",
                action,
                "Approval required. Review this exact request in the ENIGM0 desktop approval panel.",
                approval,
            )
        except (ValueError, TypeError) as exc:
            return GatewayOutcome("blocked", action, f"Approval request rejected: {exc}")

    def list_pending(self) -> list[dict]:
        now = time.time()
        with self._lock:
            expired = [
                ticket_id for ticket_id, item in self._pending.items()
                if item.ticket.expires_at <= now and ticket_id not in self._processing
            ]
            for ticket_id in expired:
                self._pending.pop(ticket_id, None)
                self.approval_gate.reject(ticket_id)

            return [
                {
                    "ticket_id": item.ticket.ticket_id,
                    "action": item.legacy_action,
                    "policy_action": item.policy_action,
                    "target": item.target,
                    "origin": item.origin,
                    "expires_at": item.ticket.expires_at,
                    "warning": (
                        "This enters text into the currently focused application when approved. Check the focus target before approving."
                        if item.legacy_action == "type"
                        else "Approval captures one screenshot on demand and sends it to the configured local Ollama vision endpoint."
                        if item.legacy_action == "vision"
                        else "Approval writes this text to the configured memory subsystem."
                        if item.legacy_action == "remember"
                        else None
                    ),
                }
                for ticket_id, item in self._pending.items()
                if ticket_id not in self._processing
                and item.ticket.expires_at > now
            ]

    def approve(self, ticket_id: str) -> dict:
        with self._lock:
            pending = self._pending.get(ticket_id)
            if pending is None or ticket_id in self._processing:
                return {"status": "not_found", "message": "Approval request not found or already handled."}
            if pending.ticket.expires_at <= time.time():
                self._pending.pop(ticket_id, None)
                self.approval_gate.reject(ticket_id)
                return {"status": "expired", "message": "Approval request expired."}
            self._processing.add(ticket_id)

        try:
            if pending.operation in {"launch_app", "open_url"}:
                # The gateway is the trusted approval boundary. Mark the ticket
                # approved here; the desktop adapter then consumes that exact
                # action/resource ticket immediately before starting the process.
                if not self.approval_gate.approve(ticket_id):
                    return {
                        "status": "expired",
                        "message": "Approval request expired.",
                    }

                if pending.operation == "launch_app":
                    result = self.desktop.launch_application(
                        pending.app_id or "",
                        ticket_id,
                    )
                else:
                    result = self.desktop.launch_url(
                        pending.target,
                        ticket_id,
                    )

                return {
                    "status": result.status.value,
                    "message": result.message,
                    "action": pending.legacy_action,
                }

            if not self.approval_gate.approve(ticket_id):
                return {"status": "expired", "message": "Approval request expired."}
            if not self.approval_gate.consume(
                ticket_id, pending.policy_action, pending.resource
            ):
                return {"status": "invalid", "message": "Approval ticket was invalid or already used."}

            message = self._executor(pending.legacy_action, pending.target)
            return {
                "status": "completed",
                "message": str(message),
                "action": pending.legacy_action,
            }
        except Exception as exc:
            return {
                "status": "error",
                "message": f"Approved action failed safely: {exc}",
                "action": pending.legacy_action,
            }
        finally:
            with self._lock:
                self._pending.pop(ticket_id, None)
                self._processing.discard(ticket_id)

    def reject(self, ticket_id: str) -> dict:
        with self._lock:
            if ticket_id not in self._pending or ticket_id in self._processing:
                return {"status": "not_found", "message": "Approval request not found or already handled."}
            self._pending.pop(ticket_id, None)
            self.approval_gate.reject(ticket_id)
        return {"status": "rejected", "message": "The requested action was rejected."}
