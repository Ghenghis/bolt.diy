"""brain_approvals.py — Pending-approval store + verdict resolver.

Phase 0 minimal: in-memory dict, threading.Event-based blocking, 5-min default
timeout, 100-entry resolved-cache (5-minute TTL) for pre-approval reuse.

Public API:
    create_approval(...) -> Approval
    get_approval(id) -> Approval | None
    resolve_approval(id, verdict, approver, reason="") -> tuple[bool, Approval | None]
    list_pending() -> list[dict]
    prune_resolved() -> None         (called opportunistically)

Used by:
    brain_capabilities.broker  (creates approvals + waits on event)
    brain_capabilities_api     (HTTP endpoint posts verdicts here)

NOT in scope (Phase 4):
    persistence across restart, multi-approver, on-call rota, email/Slack.
"""
from __future__ import annotations
import threading, time, uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Optional

# Phase 0: in-memory only. Brain restart abandons all pending approvals
# (they auto-deny with "broker-restart" effectively because their Event
# never fires and the wait()'s timeout will fire on the calling thread).

_RESOLVED_CACHE_SIZE = 100
_RESOLVED_CACHE_TTL_S = 300


@dataclass
class Approval:
    id: str
    run_id: str
    capability: str
    risk: str
    actor: str                            # who is requesting the action
    mode: str
    summary: str                          # rendered from summary_template
    inputs_redacted: dict
    created_at: float                     # monotonic
    expires_at: float                     # monotonic
    event: threading.Event = field(default_factory=threading.Event, repr=False)
    verdict: Optional[str] = None         # None | approve | deny | timeout
    approver: Optional[str] = None
    reason: Optional[str] = None

    def to_public(self) -> dict:
        # Manual dict to avoid asdict() deep-copying the threading.Event.
        return {
            "id": self.id, "run_id": self.run_id,
            "capability": self.capability, "risk": self.risk,
            "actor": self.actor, "mode": self.mode,
            "summary": self.summary,
            "inputs_redacted": dict(self.inputs_redacted),
            "created_at": self.created_at,
            "expires_at": self.expires_at,
            "verdict": self.verdict,
            "approver": self.approver,
            "reason": self.reason,
        }


_pending: "dict[str, Approval]" = {}
_pending_lock = threading.Lock()
_resolved: "OrderedDict[str, Approval]" = OrderedDict()
_resolved_lock = threading.Lock()


def _new_id() -> str:
    """Pseudo-unique id. Retries on (vanishingly unlikely) collision."""
    for _ in range(8):
        candidate = "appr_" + uuid.uuid4().hex[:12]
        with _pending_lock:
            if candidate not in _pending:
                with _resolved_lock:
                    if candidate not in _resolved:
                        return candidate
    raise RuntimeError("approval id collision after 8 attempts")


def create_approval(*, run_id: str, capability: str, risk: str,
                    actor: str, mode: str, summary: str,
                    inputs_redacted: dict,
                    timeout_s: int = 300) -> Approval:
    now = time.monotonic()
    appr = Approval(
        id=_new_id(),
        run_id=run_id or "",
        capability=capability,
        risk=risk,
        actor=actor,
        mode=mode,
        summary=summary,
        inputs_redacted=dict(inputs_redacted),
        created_at=now,
        expires_at=now + timeout_s,
    )
    with _pending_lock:
        _pending[appr.id] = appr
    return appr


def get_approval(approval_id: str) -> Optional[Approval]:
    """Look up by id in pending OR resolved cache. Returns None if unknown."""
    with _pending_lock:
        a = _pending.get(approval_id)
    if a:
        return a
    with _resolved_lock:
        return _resolved.get(approval_id)


def resolve_approval(approval_id: str, verdict: str, approver: str,
                     reason: str = "") -> "tuple[bool, Optional[Approval]]":
    """Set verdict + signal event. Returns (was_pending, approval).

    Idempotent: if already resolved, returns (False, existing) so the HTTP
    handler can produce a 409 with the winning verdict.
    """
    if verdict not in ("approve", "deny", "timeout"):
        return False, None
    with _pending_lock:
        appr = _pending.pop(approval_id, None)
    if appr is None:
        with _resolved_lock:
            return False, _resolved.get(approval_id)
    appr.verdict = verdict
    appr.approver = approver
    appr.reason = reason or None
    appr.event.set()
    with _resolved_lock:
        _resolved[approval_id] = appr
        # Cap size: drop oldest.
        while len(_resolved) > _RESOLVED_CACHE_SIZE:
            _resolved.popitem(last=False)
    return True, appr


def list_pending() -> list:
    with _pending_lock:
        return [a.to_public() for a in _pending.values()]


def prune_resolved():
    """Drop resolved entries older than TTL. Cheap; safe to call from cron."""
    cutoff = time.monotonic() - _RESOLVED_CACHE_TTL_S
    with _resolved_lock:
        stale = [k for k, v in _resolved.items() if v.created_at < cutoff]
        for k in stale:
            _resolved.pop(k, None)
