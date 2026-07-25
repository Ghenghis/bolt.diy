"""brain_capabilities.py — Capability broker, Phase 0 minimal kernel.

Per spec: docs/audit-2026-05-24/wave2-handoffs/05-CAPABILITY-BROKER-SPEC.md
Sized: ~300 LOC. Sync API. Single-process. JSONL audit. SSE-based approval.

Public surface:
    @capability(name, risk, owner, approval, ...) -- registration decorator
    broker.invoke(name, payload, *, actor, run_id, pq=None, pre_approval=None)
    broker.list_capabilities() / .get_capability(name) / .stats()
    broker.attach_proof(run_id, path)

Exceptions:
    BrokerError, ApprovalDenied, ActorNotPermitted,
    CapabilityNotFound, CapabilityFailed, BrokerMisconfigured

Risk classes (9): read, write_safe, destructive, billing, secret,
                  auth, dns, firewall, deploy
Dave-only classes: secret, auth, firewall (per spec §3).
High-risk classes that MUST have approval=required: destructive, secret, auth, firewall.

NOT in scope (Phase 4):
    scope enforcement, async API, persistent approvals, Postgres audit,
    budget meters, named FS roots, multi-channel approval.
"""
from __future__ import annotations
import json, os, sys, time, threading, hashlib, uuid
import concurrent.futures
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Callable, Optional, Any

# Local imports kept narrow -- only brain_events for SSE emission.
try:
    from brain_events import emit
    _EMIT_OK = True
except Exception:
    _EMIT_OK = False
    def emit(*a, **k): pass  # type: ignore

# Approval companion -- import lazily to allow tests to monkeypatch.
try:
    from brain_approvals import (
        Approval, create_approval, resolve_approval, get_approval,
        prune_resolved, list_pending,
    )
    _APPROVALS_OK = True
except Exception:
    _APPROVALS_OK = False

# Project-memory post-invoke hook (Wave 4B-Phase-B-Hooks, item 2).
# Sibling Wave 4B agent owns brain_project_memory.py; it may not exist yet,
# may land later, or may be reloaded. Defensive import + per-call fallback.
try:
    from brain_project_memory import scan_event as _pm_scan_event  # type: ignore
except Exception:
    _pm_scan_event = None  # type: ignore


def _fire_pm_event(cap_name: str, risk: str, status: str,
                   run_id: str, actor: str) -> None:
    """Fire-and-forget hook into brain_project_memory.scan_event.

    Called after any terminal state of a write-capable capability invocation
    (completed, failed, denied, timeout). Re-resolves the callable each call
    so a late sibling import becomes available without a brain restart.
    Never raises — visible-logs swallowed errors to stderr.
    """
    if risk == "read":
        return
    fn = _pm_scan_event
    if fn is None:
        # Re-attempt: sibling 4B may have landed brain_project_memory.py
        # after this module was first imported.
        try:
            from brain_project_memory import scan_event as _late_fn  # type: ignore
            fn = _late_fn
        except Exception:
            return  # Sibling still absent; silently no-op.
    try:
        fn({
            "cap": cap_name,
            "risk": risk,
            "status": status,
            "ts": datetime.now(timezone.utc).isoformat(
                timespec="milliseconds"
            ).replace("+00:00", "Z"),
            "run_id": run_id or "",
            "actor": actor or "",
        })
    except Exception as e:
        sys.stderr.write(
            f"[broker.post_invoke_hook] {type(e).__name__}: {e}\n"
        )


BROKER_VERSION = "0.1.0"

# ── Risk class constants ──────────────────────────────────────────────────────
RISK_CLASSES = {
    "read", "write_safe", "destructive", "billing",
    "secret", "auth", "dns", "firewall", "deploy",
}
DAVE_ONLY_RISKS = {"secret", "auth", "firewall"}
HIGH_RISK_MUST_APPROVE = {"destructive", "secret", "auth", "firewall"}
APPROVAL_MODES = {"required", "optional", "never"}

# Default 5-minute approval window (spec D-3).
DEFAULT_APPROVAL_TIMEOUT_S = 300

# Audit path -- overridable for tests.
AUDIT_PATH = os.environ.get(
    "DAVEAI_AUDIT_PATH", "/var/log/daveai/audit.jsonl"
)
PROOF_DIR = os.environ.get(
    "DAVEAI_PROOF_DIR", "/var/log/daveai/proof"
)

REDACTED = "***redacted***"
MAX_LINE_BYTES = 4096  # POSIX PIPE_BUF atomic-append boundary.

# ── v6 lane hard-block (DAVEAI-V6-HARDBLOCK-2026-05-25) ───────────────────────
# Codex owns daveai-ui-v6.html line-by-line. Any Claude-side cap that touches
# the v6 HTML (or its index symlink) is a CLAUDE.md stop-condition violation.
# This list is checked at broker.invoke() entry -- see _check_v6_lane_violation
# and the call site below. Sentinel: DAVEAI-V6-HARDBLOCK-2026-05-25.
FORBIDDEN_V6_PATHS: tuple = (
    "daveai-ui-v6.html",
    "/var/www/agentic-website/daveai-ui-v6.html",
    "website/daveai-ui-v6.html",
    "agentic-website/daveai-ui-v6.html",
)


# ── Exceptions (all public; HTTP layer maps to clean responses) ───────────────
class BrokerError(Exception): pass
class ApprovalDenied(BrokerError): pass
class ActorNotPermitted(BrokerError): pass
class CapabilityNotFound(BrokerError): pass
class CapabilityFailed(BrokerError): pass
class BrokerMisconfigured(BrokerError): pass


class LaneViolation(ActorNotPermitted):
    """Raised when a cap invocation would cross a lane boundary that the
    Claude-side broker is forbidden to cross.

    The canonical case is any cap that would write to daveai-ui-v6.html,
    which is Codex's territory per CLAUDE.md stop-conditions. We subclass
    ActorNotPermitted so existing audit/HTTP error paths handle it cleanly
    without needing new error-class plumbing.
    """
    pass


# Field names whose VALUE is a path/target. Strings in these fields are scanned
# for forbidden v6 paths. Content/body fields (content, text, body, data, code,
# html, source) are NOT in this list -- writing a HANDOFF NOTE that mentions
# v6 in its body is legitimate and must not be over-blocked.
_PATH_TARGET_FIELDS: frozenset = frozenset((
    "path", "filepath", "file_path", "target_path", "dest_path",
    "out_path", "output_path", "filename", "file", "filename",
    "dest", "target", "to", "src", "source_path", "from",
    "paths_to_write", "created_files", "files_written",
    "html_files", "files", "paths", "outputs", "writes",
    "destination", "location",
))


def _stringify_path_fields(value, _depth: int = 0, _in_path_field: bool = False):
    """Yield string fragments that came from path-target fields.

    Recursion rule: when entering a value whose KEY is in _PATH_TARGET_FIELDS,
    every string at or below that key is treated as a potential path. Keys
    OUTSIDE that set are not yielded; this prevents content/body strings from
    triggering the lane gate when they happen to mention v6 in documentation.

    Top-level dict scanning also yields the keys themselves -- a payload like
    {"daveai-ui-v6.html": "..."} treats the key as a path target since cap
    callers occasionally use the path as a dict key.
    """
    if _depth > 6:
        return
    if value is None:
        return
    if isinstance(value, str):
        if _in_path_field:
            yield value
        return
    if isinstance(value, (int, float, bool)):
        return
    if isinstance(value, dict):
        for k, v in value.items():
            key_lc = k.lower() if isinstance(k, str) else ""
            is_path_field = key_lc in _PATH_TARGET_FIELDS
            # Treat the KEY itself as a possible path-bearing string if it
            # looks like a path (slash or .html). This catches caps that use
            # the path as a dict key.
            if isinstance(k, str) and ("/" in k or k.lower().endswith(".html")):
                yield k
            # Recurse into value; if this key is a path field, propagate the
            # flag so nested strings (list of paths, dict of {file: meta})
            # also get scanned.
            yield from _stringify_path_fields(
                v, _depth + 1, _in_path_field=is_path_field or _in_path_field,
            )
        return
    if isinstance(value, (list, tuple, set)):
        # Lists inside a path-field propagate the flag; lists outside it do
        # not unless their items are dicts (which get keyed scanning).
        for item in value:
            yield from _stringify_path_fields(
                item, _depth + 1, _in_path_field=_in_path_field,
            )
        return
    if _in_path_field:
        try:
            yield str(value)
        except Exception:
            return


def _check_v6_lane_violation(payload) -> Optional[str]:
    """Return a violating substring if any PATH-FIELD string in payload
    matches a forbidden v6 path, else None.

    Used by broker.invoke() and the brain_graph _react chokepoint as a
    pre-execution gate. Refuses any cap call whose path-bearing args/kwargs
    reference daveai-ui-v6.html (Codex's territory). Content/body fields are
    intentionally NOT scanned -- documentation, handoff notes, and tests that
    mention v6 in their body are legitimate writes and must not be blocked.
    """
    if payload is None:
        return None
    for fragment in _stringify_path_fields(payload, _in_path_field=False):
        if not fragment:
            continue
        lower = fragment.lower()
        for needle in FORBIDDEN_V6_PATHS:
            if needle.lower() in lower:
                return needle
    return None


# Human-readable refusal text re-used by every chokepoint (broker.invoke +
# brain_graph._react + brain_alice_tool_dispatch). Keeping the message in one
# place means GATE-SMITH only has to grep one constant.
V6_LANE_REFUSAL_TEMPLATE = (
    "LaneViolation: Codex lane file '{needle}' cannot be written by "
    "Claude-side caps. Use the Codex handoff protocol: write a CLAUDE-HANDOFF-"
    "FOR-CODEX.md note and let Codex own the v6 edit."
)


# ── Capability record ─────────────────────────────────────────────────────────
@dataclass
class Capability:
    name: str
    risk: str
    owner: str
    approval: str = "never"           # required | optional | never
    scope: list = field(default_factory=list)
    redact_inputs: list = field(default_factory=list)
    redact_outputs: list = field(default_factory=list)
    summary_template: str = ""
    timeout_s: int = 60
    approval_timeout_s: int = DEFAULT_APPROVAL_TIMEOUT_S
    audit_read: bool = False
    fn: Optional[Callable] = None
    actor_restricted: Optional[list] = None  # extra-strict actor gating beyond DAVE_ONLY_RISKS

    def to_public(self) -> dict:
        # Safe-to-expose subset (no fn, no redaction key lists).
        return {
            "name": self.name, "risk": self.risk, "owner": self.owner,
            "approval": self.approval, "scope": list(self.scope),
            "timeout_s": self.timeout_s,
            "approval_timeout_s": self.approval_timeout_s,
            "dave_only": self.risk in DAVE_ONLY_RISKS,
            "summary_template": self.summary_template,
            "actor_restricted": list(self.actor_restricted or []),
        }


# ── Redaction helpers ─────────────────────────────────────────────────────────
def _redact_dict(d: dict, keys: list) -> dict:
    """Top-level only per spec §2; nested-key globbing is Phase 4."""
    if not isinstance(d, dict):
        return d
    out = {}
    keys_lc = {k.lower() for k in keys}
    for k, v in d.items():
        if k.lower() in keys_lc:
            out[k] = REDACTED
        else:
            out[k] = v
    return out


def _render_summary(template: str, payload_redacted: dict) -> str:
    """str.format against redacted payload so secrets never reach the modal."""
    if not template:
        return ""
    try:
        return template.format(**payload_redacted)
    except Exception:
        # Missing key or bad template: degrade to template itself, not exception.
        return template


# ── Audit writer ──────────────────────────────────────────────────────────────
_audit_lock = threading.Lock()


def _ensure_audit_dir():
    """Create audit dir on first use. Fail loud if it can't be made."""
    d = os.path.dirname(AUDIT_PATH)
    if d and not os.path.isdir(d):
        try:
            os.makedirs(d, exist_ok=True)
            os.chmod(d, 0o750)
        except Exception as e:
            sys.stderr.write(
                f"[broker] cannot create audit dir {d}: {type(e).__name__}: {e}\n"
            )


def _write_audit(entry: dict):
    """Append one JSON line to AUDIT_PATH. Fail-closed: raise on write fail.

    Atomicity: single FD opened in append mode per call; POSIX guarantees
    atomic writes <= PIPE_BUF (4096B). We pre-check line length and add
    'truncated: true' if needed.
    """
    _ensure_audit_dir()
    line = json.dumps(entry, default=str, separators=(",", ":")) + "\n"
    if len(line.encode("utf-8")) > MAX_LINE_BYTES:
        # Best-effort truncate: clip inputs/outputs blobs.
        clipped = dict(entry)
        if "inputs_redacted" in clipped:
            clipped["inputs_redacted"] = {"_truncated": True}
        if "outputs_redacted" in clipped:
            clipped["outputs_redacted"] = {"_truncated": True}
        clipped["truncated"] = True
        line = json.dumps(clipped, default=str, separators=(",", ":")) + "\n"
    with _audit_lock:
        try:
            with open(AUDIT_PATH, "a", encoding="utf-8") as f:
                f.write(line)
                f.flush()
                try: os.fsync(f.fileno())
                except Exception: pass
        except Exception as e:
            sys.stderr.write(
                f"[broker] AUDIT WRITE FAILED: {type(e).__name__}: {e}\n"
            )
            raise BrokerError(f"audit write failed: {type(e).__name__}")


# ── Broker (module-level singleton) ───────────────────────────────────────────
class _Broker:
    def __init__(self):
        self._by_name: dict = {}
        self._by_risk: dict = {r: [] for r in RISK_CLASSES}
        self._lock = threading.Lock()
        self._proofs: dict = {}  # run_id -> [paths]
        self._stats = {
            "invocations": 0, "completed": 0, "denied": 0,
            "timeout": 0, "actor_rejected": 0, "failed": 0,
            "registry_miss": 0, "by_risk": {r: 0 for r in RISK_CLASSES},
        }
        self._stats_lock = threading.Lock()
        self._frozen = False  # set True at startup self-check

    def register(self, cap: Capability):
        if not cap.name:
            raise BrokerMisconfigured("capability name is required")
        if cap.risk not in RISK_CLASSES:
            raise BrokerMisconfigured(
                f"unknown risk class '{cap.risk}'. Valid: {sorted(RISK_CLASSES)}"
            )
        if cap.approval not in APPROVAL_MODES:
            raise BrokerMisconfigured(
                f"unknown approval mode '{cap.approval}'. Valid: {sorted(APPROVAL_MODES)}"
            )
        if not cap.owner:
            raise BrokerMisconfigured(f"capability '{cap.name}' missing owner")
        if cap.risk in HIGH_RISK_MUST_APPROVE and cap.approval != "required":
            raise BrokerMisconfigured(
                f"capability '{cap.name}' risk={cap.risk} MUST have approval='required'"
            )
        with self._lock:
            if cap.name in self._by_name:
                raise BrokerMisconfigured(f"duplicate capability name: {cap.name}")
            self._by_name[cap.name] = cap
            self._by_risk.setdefault(cap.risk, []).append(cap)

    def get_capability(self, name: str) -> Optional[Capability]:
        return self._by_name.get(name)

    def list_capabilities(self) -> list:
        return [c.to_public() for c in self._by_name.values()]

    def stats(self) -> dict:
        with self._stats_lock:
            return dict(self._stats, by_risk=dict(self._stats["by_risk"]))

    def _bump(self, key: str, risk: str = ""):
        with self._stats_lock:
            if key:
                self._stats[key] = self._stats.get(key, 0) + 1
            if risk:
                self._stats["by_risk"][risk] = self._stats["by_risk"].get(risk, 0) + 1

    def attach_proof(self, run_id: str, path: str):
        if not run_id or not path:
            return
        self._proofs.setdefault(run_id, []).append(str(path))

    def _take_proof(self, run_id: str) -> Optional[str]:
        if run_id not in self._proofs:
            return None
        paths = self._proofs.pop(run_id, [])
        return paths[-1] if paths else None

    def _current_mode(self) -> Optional[str]:
        try:
            from brain_modes import current_mode  # type: ignore
            return current_mode()
        except Exception:
            return None

    def _payload_hash(self, name: str, payload_redacted: dict) -> str:
        raw = name + "|" + json.dumps(payload_redacted, sort_keys=True, default=str)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    def invoke(self, name: str, payload: dict, *,
               actor: str, run_id: str, pq=None,
               pre_approval: Optional[str] = None) -> Any:
        """Single entry point. Returns wrapped fn's result or raises."""
        if not actor:
            raise BrokerError("actor is required")
        if payload is None:
            payload = {}
        if not isinstance(payload, dict):
            raise BrokerError("payload must be a dict")

        self._bump("invocations")

        # ── v6 lane hard-block (DAVEAI-V6-HARDBLOCK-2026-05-25) ─────────────
        # Refuse any cap call whose args/kwargs reference daveai-ui-v6.html.
        # We check BEFORE registry lookup so even probe-style unknown caps
        # carrying a v6 path are visibly refused. The audit row records the
        # violating needle in `error`. This is intentionally separate from the
        # actor_restricted machinery -- it's an architectural lane gate, not a
        # per-cap permission, so it applies regardless of cap identity.
        _v6_needle = _check_v6_lane_violation(payload)
        if _v6_needle is not None:
            self._bump("actor_rejected")
            try:
                _write_audit(self._audit_base(
                    run_id=run_id, actor=actor, name=name, cap=None,
                    payload={"_lane_violation_needle": _v6_needle},
                    status="actor_rejected",
                    error=f"lane_violation_v6: forbidden path '{_v6_needle}'",
                ))
            except Exception:
                pass
            raise LaneViolation(
                V6_LANE_REFUSAL_TEMPLATE.format(needle=_v6_needle)
            )

        cap = self._by_name.get(name)
        if cap is None:
            self._bump("registry_miss")
            # Audit even unknown capabilities so probes are visible.
            try:
                _write_audit(self._audit_base(
                    run_id=run_id, actor=actor, name=name, cap=None,
                    payload={}, status="registry_miss", error=f"unknown capability: {name}",
                ))
            except Exception:
                pass
            raise CapabilityNotFound(f"unknown capability: {name}")

        self._bump("", risk=cap.risk)

        # Per-cap actor restriction (extra-strict beyond DAVE_ONLY_RISKS).
        if cap.actor_restricted and actor not in cap.actor_restricted:
            self._bump("actor_rejected")
            payload_red = _redact_dict(payload, cap.redact_inputs)
            _write_audit(self._audit_base(
                run_id=run_id, actor=actor, name=name, cap=cap,
                payload=payload_red, status="actor_rejected",
                error=f"actor '{actor}' not in actor_restricted={cap.actor_restricted}",
            ))
            raise ActorNotPermitted(
                f"capability '{name}' restricted to {cap.actor_restricted}, not '{actor}'"
            )

        # Dave-only enforcement.
        if cap.risk in DAVE_ONLY_RISKS and actor != "user:dave":
            self._bump("actor_rejected")
            payload_red = _redact_dict(payload, cap.redact_inputs)
            _write_audit(self._audit_base(
                run_id=run_id, actor=actor, name=name, cap=cap,
                payload=payload_red, status="actor_rejected",
                error=f"dave-only capability (risk={cap.risk})",
            ))
            raise ActorNotPermitted(
                f"capability '{name}' is dave-only (risk={cap.risk})"
            )

        payload_red = _redact_dict(payload, cap.redact_inputs)
        summary = _render_summary(cap.summary_template, payload_red)
        mode = self._current_mode()

        # Approval gate.
        approval = None
        approval_latency_ms = None
        if cap.approval == "required":
            # Pre-approval shortcut.
            if pre_approval and _APPROVALS_OK:
                prior = get_approval(pre_approval)
                if (prior and prior.verdict == "approve"
                        and prior.capability == name
                        and self._payload_hash(name, payload_red) == self._payload_hash(name, prior.inputs_redacted)):
                    approval = prior  # reuse
                    approval_latency_ms = 0
            if approval is None:
                if not _APPROVALS_OK:
                    raise BrokerError("approvals module unavailable")
                # Fail-closed if there is no SSE channel AND no bus listener.
                if pq is None and not self._has_bus_listener():
                    self._bump("denied")
                    _write_audit(self._audit_base(
                        run_id=run_id, actor=actor, name=name, cap=cap,
                        payload=payload_red, status="denied",
                        error="no approval channel available",
                    ))
                    _fire_pm_event(name, cap.risk, "denied", run_id, actor)
                    raise ApprovalDenied("no approval channel available")
                approval = create_approval(
                    run_id=run_id, capability=name, risk=cap.risk,
                    actor=actor, mode=mode or "",
                    summary=summary, inputs_redacted=payload_red,
                    timeout_s=cap.approval_timeout_s,
                )
                self._emit_approval_event(pq, approval, "approval_required")
                t0 = time.monotonic()
                granted = approval.event.wait(timeout=cap.approval_timeout_s)
                approval_latency_ms = int((time.monotonic() - t0) * 1000)
                if not granted:
                    resolve_approval(approval.id, "timeout", approver="system")
                    self._bump("timeout")
                    self._emit_approval_event(pq, approval, "approval_timeout")
                    _write_audit(self._audit_base(
                        run_id=run_id, actor=actor, name=name, cap=cap,
                        payload=payload_red, status="timeout",
                        approval_id=approval.id,
                        approval_latency_ms=approval_latency_ms,
                        error=f"timeout after {cap.approval_timeout_s}s",
                    ))
                    _fire_pm_event(name, cap.risk, "timeout", run_id, actor)
                    raise ApprovalDenied(f"timeout after {cap.approval_timeout_s}s")
                if approval.verdict != "approve":
                    self._bump("denied")
                    self._emit_approval_event(pq, approval, "approval_denied")
                    _write_audit(self._audit_base(
                        run_id=run_id, actor=actor, name=name, cap=cap,
                        payload=payload_red, status="denied",
                        approval_id=approval.id,
                        approver=approval.approver,
                        approval_latency_ms=approval_latency_ms,
                        error=approval.reason or "denied",
                    ))
                    _fire_pm_event(name, cap.risk, "denied", run_id, actor)
                    raise ApprovalDenied(approval.reason or "denied")
                # Approved -- emit granted event for UI sync.
                self._emit_approval_event(pq, approval, "approval_granted")

        elif cap.approval == "optional":
            # Run immediately, post-hoc revoke toast.
            if _APPROVALS_OK and (pq is not None or self._has_bus_listener()):
                approval = create_approval(
                    run_id=run_id, capability=name, risk=cap.risk,
                    actor=actor, mode=mode or "",
                    summary=summary, inputs_redacted=payload_red,
                    timeout_s=cap.approval_timeout_s,
                )
                self._emit_approval_event(pq, approval, "approval_optional")

        # Execute wrapped fn with timeout.
        if cap.fn is None:
            raise BrokerError(f"capability '{name}' has no implementation")

        ctx = {"run_id": run_id, "actor": actor}
        t0 = time.monotonic()
        result = None
        status = "completed"
        err = None
        outputs_red = None
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                fut = pool.submit(cap.fn, **payload, **ctx)
                result = fut.result(timeout=cap.timeout_s)
            if isinstance(result, dict):
                outputs_red = _redact_dict(result, cap.redact_outputs)
            else:
                outputs_red = {"value": result if not cap.redact_outputs else REDACTED}
        except concurrent.futures.TimeoutError as e:
            status = "failed"
            err = f"TimeoutError: capability exceeded {cap.timeout_s}s"
            self._bump("failed")
        except BrokerError:
            raise
        except Exception as e:
            status = "failed"
            err = f"{type(e).__name__}: {str(e).splitlines()[0][:160]}"
            self._bump("failed")
            duration_ms = int((time.monotonic() - t0) * 1000)
            _write_audit(self._audit_base(
                run_id=run_id, actor=actor, name=name, cap=cap,
                payload=payload_red, status=status, error=err,
                approval_id=approval.id if approval else None,
                approver=approval.approver if approval else None,
                approval_latency_ms=approval_latency_ms,
                outputs=None, duration_ms=duration_ms,
            ))
            _fire_pm_event(name, cap.risk, status, run_id, actor)
            raise CapabilityFailed(err) from e

        duration_ms = int((time.monotonic() - t0) * 1000)
        if status == "completed":
            self._bump("completed")

        # Decide audit policy for read.
        do_audit = True
        if cap.risk == "read" and not cap.audit_read:
            do_audit = False

        if do_audit or status == "failed":
            _write_audit(self._audit_base(
                run_id=run_id, actor=actor, name=name, cap=cap,
                payload=payload_red, status=status, error=err,
                approval_id=approval.id if approval else None,
                approver=approval.approver if approval else None,
                approval_latency_ms=approval_latency_ms,
                outputs=outputs_red, duration_ms=duration_ms,
            ))

        # Wave 4B-Phase-B-Hooks item 2: project-memory post-invoke hook.
        # Fires for both terminal states reaching here (completed, fall-through
        # failed from TimeoutError). Gated to non-read risks inside _fire_pm_event.
        _fire_pm_event(name, cap.risk, status, run_id, actor)

        if status == "failed":
            raise CapabilityFailed(err or "unknown failure")
        return result

    # ── helpers ───────────────────────────────────────────────────────────────
    def _emit_approval_event(self, pq, approval, evt_type: str):
        if not _EMIT_OK:
            return
        try:
            emit(
                pq, evt_type,
                agent="broker", phase="approval", progress=0,
                msg=approval.summary or approval.capability,
                approval_id=approval.id,
                run_id=approval.run_id,
                capability=approval.capability,
                risk=approval.risk,
                mode=approval.mode,
                actor=approval.actor,
                summary=approval.summary,
                inputs=approval.inputs_redacted,
                expires_in_s=max(0, int(approval.expires_at - time.monotonic())),
                dave_only=(approval.risk in DAVE_ONLY_RISKS),
            )
        except Exception as e:
            sys.stderr.write(f"[broker] emit failed: {type(e).__name__}: {e}\n")

    def _has_bus_listener(self) -> bool:
        try:
            from brain_events import _bus_listeners, _bus_lock
            with _bus_lock:
                return len(_bus_listeners) > 0
        except Exception:
            return False

    def _audit_base(self, *, run_id, actor, name, cap, payload, status,
                    error=None, approval_id=None, approver=None,
                    approval_latency_ms=None, outputs=None, duration_ms=None):
        proof = self._take_proof(run_id) if status in ("completed", "failed") else None
        return {
            "broker_version": BROKER_VERSION,
            "run_id": run_id or "",
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds")
                  .replace("+00:00", "Z"),
            "actor": actor,
            "actor_session": None,
            "capability": name,
            "risk": cap.risk if cap else "unknown",
            "scope": list(cap.scope) if cap else [],
            "owner": cap.owner if cap else None,
            "mode": self._current_mode(),
            "inputs_redacted": payload,
            "outputs_redacted": outputs,
            "status": status,
            "approval_id": approval_id,
            "approver": approver,
            "approval_latency_ms": approval_latency_ms,
            "duration_ms": duration_ms,
            "error": error,
            "proof_artifact": proof,
        }


# Module-level singleton.
broker = _Broker()


# ── Decorator ─────────────────────────────────────────────────────────────────
def capability(*, name: str, risk: str, owner: str,
               approval: str = "never", scope: Optional[list] = None,
               redact_inputs: Optional[list] = None,
               redact_outputs: Optional[list] = None,
               summary_template: str = "", timeout_s: int = 60,
               approval_timeout_s: int = DEFAULT_APPROVAL_TIMEOUT_S,
               audit_read: bool = False,
               actor_restricted: Optional[list] = None):
    """Register a function as a named capability.

    Wrapped function will be called as fn(**payload, run_id=..., actor=...).
    Capabilities should accept run_id and actor as kwargs.
    """
    def decorator(fn: Callable):
        cap = Capability(
            name=name, risk=risk, owner=owner, approval=approval,
            scope=list(scope or []),
            redact_inputs=list(redact_inputs or []),
            redact_outputs=list(redact_outputs or []),
            summary_template=summary_template, timeout_s=timeout_s,
            approval_timeout_s=approval_timeout_s,
            audit_read=audit_read, fn=fn,
            actor_restricted=list(actor_restricted) if actor_restricted else None,
        )
        broker.register(cap)
        # Preserve wrapped function so callers can still introspect.
        fn._capability = cap  # type: ignore[attr-defined]
        return fn
    return decorator


# Convenience for callers that want a raw shortcut.
def invoke(name: str, payload: dict, *, actor: str, run_id: str,
           pq=None, pre_approval: Optional[str] = None):
    return broker.invoke(name, payload, actor=actor, run_id=run_id,
                         pq=pq, pre_approval=pre_approval)


# ── Wave-D1-Workflow caps ─────────────────────────────────────────────────────
# Task: DAVEAI-WAVE-D1-WORKFLOW-2026-05-25 (claude-wave-d1-workflow-builder)
# Dispatch UTC: 2026-05-26T04:19:09Z
#
# Register 4 broker capabilities that wrap brain_workflow CRUD/state-machine.
# Going through the broker (instead of importing brain_workflow directly in
# every caller) gives us the JSONL audit log, run_id correlation, and the
# Tool-Dispatch V2 schema (Alice can naturally invoke these from chat because
# they are write_safe / read with approval=never — V2 excludes destructive
# and approval-required caps from the LLM-offered schema).
#
# All 4 caps:  approval=never, NOT actor_restricted, NOT destructive.
# Therefore Wave F sweep cap count goes 70 -> 74; nothing else moves.
#
# Best-effort import so brain_capabilities still imports cleanly even if
# brain_workflow lands later or fails to load (during partial rollout).
def _register_workflow_caps() -> int:
    """Register the 4 workflow.* broker capabilities. Returns count registered."""
    try:
        import brain_workflow as _wf  # type: ignore
    except Exception as _e:
        sys.stderr.write(
            f"[broker.workflow_caps] brain_workflow unavailable: "
            f"{type(_e).__name__}: {_e}\n"
        )
        return 0

    def _start_fn(*, session_id: str = "",
                  template_name: str = "freeform",
                  steps: Optional[list] = None,
                  run_id: str = "", actor: str = "") -> dict:
        wf = _wf.create_workflow(
            session_id=session_id,
            template_name=template_name,
            steps=steps or [],
        )
        return wf.to_dict()

    def _read_fn(*, id: str = "", run_id: str = "", actor: str = "") -> Optional[dict]:
        if not id:
            return None
        wf = _wf.get_workflow(id)
        return wf.to_dict() if wf else None

    def _advance_fn(*, id: str = "",
                    advance_data: Optional[dict] = None,
                    run_id: str = "", actor: str = "") -> dict:
        if not id:
            raise _wf.WorkflowError("id required for workflow.advance")
        wf = _wf.advance_workflow(id, advance_data)
        return wf.to_dict()

    def _cancel_fn(*, id: str = "",
                   reason: str = "",
                   run_id: str = "", actor: str = "") -> dict:
        if not id:
            raise _wf.WorkflowError("id required for workflow.cancel")
        wf = _wf.cancel_workflow(id, reason=reason or "")
        return wf.to_dict()

    specs = (
        Capability(
            name="workflow.start",
            risk="write_safe",
            owner="workflow",
            approval="never",
            summary_template="Start workflow (session={session_id}, template={template_name})",
            timeout_s=15,
            fn=_start_fn,
        ),
        Capability(
            name="workflow.read",
            risk="read",
            owner="workflow",
            approval="never",
            summary_template="Read workflow {id}",
            timeout_s=5,
            fn=_read_fn,
        ),
        Capability(
            name="workflow.advance",
            risk="write_safe",
            owner="workflow",
            approval="never",
            summary_template="Advance workflow {id}",
            timeout_s=15,
            fn=_advance_fn,
        ),
        Capability(
            name="workflow.cancel",
            risk="write_safe",
            owner="workflow",
            approval="never",
            summary_template="Cancel workflow {id} (reason={reason})",
            timeout_s=10,
            fn=_cancel_fn,
        ),
    )
    n = 0
    for cap in specs:
        try:
            broker.register(cap)
            n += 1
        except Exception as _re:
            sys.stderr.write(
                f"[broker.workflow_caps] register '{cap.name}' failed: "
                f"{type(_re).__name__}: {_re}\n"
            )
    return n


# Import-time side effect: register the 4 workflow caps. Never raises.
try:
    _WORKFLOW_CAPS_REGISTERED = _register_workflow_caps()
except Exception as _e:  # pragma: no cover
    _WORKFLOW_CAPS_REGISTERED = 0
    sys.stderr.write(
        f"[broker.workflow_caps] unexpected failure: "
        f"{type(_e).__name__}: {_e}\n"
    )


# ── Wave-D3-Template caps ─────────────────────────────────────────────────────
# Task: DAVEAI-WAVE-D3-TEMPLATES-2026-05-26 (claude-wave-d3-templates-builder)
# Dispatch UTC: 2026-05-26T05:08:47Z
#
# Register one broker capability per workflow template under brain_workflows/:
#   workflow.template.audit_repo.run
#   workflow.template.propose_fix.run
#   workflow.template.research_topic.run
#   workflow.template.e2e_proof.run
#
# Each template cap:
#   1. Creates a new dv_workflow row (template_name=<name>, planned steps).
#   2. Runs the template's linear pipeline via brain_workflows.execute_template,
#      which calls broker.invoke() per step (every step cap MUST already exist).
#   3. Transitions the workflow row 'completed' or 'failed' at the end.
#   4. Returns the structured run result {template, workflow_id, status,
#      step_results, summary, error}.
#
# Risk = write_safe (creates workflow row + invokes write_safe sub-caps).
# Approval = never (matches D1's workflow.* caps; Tool-Dispatch V2 surfaces
# these to Alice without a modal).
# NOT actor_restricted (any actor can invoke; the underlying caps still
# enforce their own DAVE_ONLY / actor_restricted rules at the sub-call).
#
# Wave F sweep cap count moves 74 -> 78. No other caps move.
#
# Multi-agent dispatch is OUT OF SCOPE for D3 (deferred to Wave E per user).
# No template module is allowed to call hermes.claim_task with role=worker or
# otherwise spawn a sub-agent. The template runner ONLY invokes the broker
# caps listed in its spec['steps'].
def _register_workflow_template_caps() -> int:
    """Register the 4 workflow.template.*.run broker capabilities.

    Returns the number of caps registered. Best-effort: if brain_workflows
    is unavailable (partial rollout, missing package), logs to stderr and
    returns 0 instead of raising.
    """
    try:
        import brain_workflows as _wftpl  # type: ignore
        import brain_workflow as _wf  # type: ignore
    except Exception as _e:
        sys.stderr.write(
            f"[broker.workflow_template_caps] dependency unavailable: "
            f"{type(_e).__name__}: {_e}\n"
        )
        return 0

    def _make_template_fn(_tpl_name: str):
        """Closure factory: returns a cap fn bound to one template name."""
        def _tpl_fn(*, session_id: str = "",
                    inputs: Optional[dict] = None,
                    run_id: str = "", actor: str = "") -> dict:
            spec_dict = _wftpl.get_template(_tpl_name)
            if spec_dict is None:
                # Template vanished between registration and invocation —
                # surface a structured error, do not raise.
                return {
                    "template": _tpl_name,
                    "workflow_id": None,
                    "status": "failed",
                    "step_results": [],
                    "summary": "",
                    "error": f"unknown template: {_tpl_name}",
                }

            inputs_dict = dict(inputs or {})
            # Create the workflow row up front so step events + the final
            # transition all attach to a single dv_workflow id.
            planned_steps = [
                {"cap_name": s.get("cap"), "args": None,
                 "result": None, "status": "pending"}
                for s in (spec_dict.get("steps") or [])
            ]
            try:
                wf = _wf.create_workflow(
                    session_id=session_id or f"template-{_tpl_name}",
                    template_name=_tpl_name,
                    steps=planned_steps,
                )
            except Exception as _ce:
                return {
                    "template": _tpl_name,
                    "workflow_id": None,
                    "status": "failed",
                    "step_results": [],
                    "summary": "",
                    "error": (
                        f"create_workflow failed: "
                        f"{type(_ce).__name__}: {_ce}"
                    ),
                }

            # Run the template pipeline. execute_template handles state
            # transitions (pending -> running -> completed|failed) and
            # appends each step's result to dv_workflow.steps.
            return _wftpl.execute_template(
                name=_tpl_name,
                workflow_id=wf.id,
                broker_invoke=broker.invoke,
                ctx={"actor": actor, "run_id": run_id},
                inputs=inputs_dict,
            )
        _tpl_fn.__name__ = f"_tpl_fn_{_tpl_name}"
        return _tpl_fn

    n = 0
    for _name in _wftpl.list_templates():
        cap_name = f"workflow.template.{_name}.run"
        try:
            broker.register(Capability(
                name=cap_name,
                risk="write_safe",
                owner="workflow",
                approval="never",
                summary_template=(
                    f"Run workflow template '{_name}' "
                    "(session={session_id})"
                ),
                timeout_s=180,
                fn=_make_template_fn(_name),
            ))
            n += 1
        except Exception as _re:
            sys.stderr.write(
                f"[broker.workflow_template_caps] register '{cap_name}' "
                f"failed: {type(_re).__name__}: {_re}\n"
            )
    return n


# Import-time side effect: register the template caps. Never raises.
try:
    _WORKFLOW_TEMPLATE_CAPS_REGISTERED = _register_workflow_template_caps()
except Exception as _e:  # pragma: no cover
    _WORKFLOW_TEMPLATE_CAPS_REGISTERED = 0
    sys.stderr.write(
        f"[broker.workflow_template_caps] unexpected failure: "
        f"{type(_e).__name__}: {_e}\n"
    )
