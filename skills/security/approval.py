"""One-time, expiring approval tickets for ENIGM0 actions.

The gate only stores and validates approvals. A trusted API/UI layer must call
approve() only after the user explicitly approves the exact preview.
"""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class ApprovalTicket:
    ticket_id: str
    action: str
    resource: str
    expires_at: float


@dataclass
class _TicketState:
    action: str
    resource: str
    expires_at: float
    approved: bool = False


class ApprovalGate:
    """Thread-safe, in-memory, one-use approval registry."""

    def __init__(self, default_ttl_seconds: int = 90) -> None:
        if default_ttl_seconds < 1 or default_ttl_seconds > 900:
            raise ValueError("default_ttl_seconds must be between 1 and 900")
        self.default_ttl_seconds = default_ttl_seconds
        self._tickets: dict[str, _TicketState] = {}
        self._lock = threading.Lock()

    def request(
        self,
        action: str,
        resource: str,
        ttl_seconds: int | None = None,
    ) -> ApprovalTicket:
        action = (action or "").strip()
        resource = (resource or "").strip()
        if not action or not resource:
            raise ValueError("action and resource are required")

        ttl = self.default_ttl_seconds if ttl_seconds is None else ttl_seconds
        if ttl < 1 or ttl > 900:
            raise ValueError("ttl_seconds must be between 1 and 900")

        expires_at = time.time() + ttl
        ticket_id = uuid.uuid4().hex
        with self._lock:
            self._tickets[ticket_id] = _TicketState(
                action=action,
                resource=resource,
                expires_at=expires_at,
            )
        return ApprovalTicket(ticket_id, action, resource, expires_at)

    def approve(self, ticket_id: str) -> bool:
        """Mark a pending ticket approved; returns False for unknown/expired tickets."""
        now = time.time()
        with self._lock:
            state = self._tickets.get(ticket_id)
            if state is None:
                return False
            if state.expires_at <= now:
                del self._tickets[ticket_id]
                return False
            state.approved = True
            return True

    def reject(self, ticket_id: str) -> bool:
        """Remove a ticket, whether pending or approved."""
        with self._lock:
            return self._tickets.pop(ticket_id, None) is not None

    def consume(self, ticket_id: str, action: str, resource: str) -> bool:
        """Consume a matching approval exactly once."""
        now = time.time()
        with self._lock:
            state = self._tickets.pop(ticket_id, None)
            if state is None:
                return False
            return (
                state.expires_at > now
                and state.approved
                and state.action == action
                and state.resource == resource
            )
