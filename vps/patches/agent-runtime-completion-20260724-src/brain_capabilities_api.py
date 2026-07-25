"""brain_capabilities_api.py — HTTP surface for the broker (Phase 0).

Routes:
    POST  /api/approvals/{approval_id}  (approve | deny)        [require_admin]
    GET   /api/approvals/pending         list pending approvals [require_admin]
    GET   /api/capabilities              list registered caps   [public]
    POST  /api/capabilities/invoke       admin smoke-test invoke [require_admin]

This module ALSO contains the two Phase-0 demo capabilities:
    memory.read_session     -- risk=read,        approval=never
    cloudflare.dns_update   -- risk=dns,         approval=required (HIGH-risk)
so that `GET /api/capabilities` returns something and the approval flow can be
exercised end-to-end via curl.
"""
from __future__ import annotations
import threading
from fastapi import APIRouter, HTTPException, Request, Depends
from brain_capabilities import (
    broker, capability, ApprovalDenied, ActorNotPermitted,
    CapabilityNotFound, CapabilityFailed, BrokerError, BROKER_VERSION,
)
from brain_approvals import resolve_approval, get_approval, list_pending
from brain_auth import require_admin

# NOTE: nginx strips /api/ — keep routes as /X not /api/X (nginx-prefix-collision rule)
router = APIRouter()


# ── Demo capabilities (Phase 0 smoke tests) ───────────────────────────────────
# These prove (a) registry works, (b) low-risk runs immediately, (c) high-risk
# pauses for approval. They do nothing destructive themselves.

@capability(
    name="memory.read_session",
    risk="read",
    owner="memory",
    approval="never",
    scope=["session:read"],
    summary_template="Read session memory for {session_id}",
    timeout_s=10,
    audit_read=False,
)
def _cap_memory_read_session(*, session_id: str = "", run_id: str = "", actor: str = ""):
    """Demo low-risk capability. Returns a small stub. Not wired to real chat DB."""
    return {
        "session_id": session_id,
        "turns": 0,
        "note": "demo stub -- Phase 0; real wiring lands in Phase 1.",
    }


@capability(
    name="cloudflare.dns_update",
    risk="dns",
    owner="ops",
    approval="required",
    scope=["zone:write"],
    redact_inputs=["api_token", "authorization"],
    redact_outputs=["raw_response"],
    summary_template="Update DNS for zone {zone_id} record {record_id} -> {value}",
    timeout_s=30,
    approval_timeout_s=300,
)
def _cap_cloudflare_dns_update(*, zone_id: str = "", record_id: str = "",
                               value: str = "", api_token: str = "",
                               run_id: str = "", actor: str = ""):
    """Demo HIGH-risk capability. Does NOT actually call Cloudflare.

    This is a stub so the approval flow can be exercised safely. Real
    Cloudflare integration lands later behind the same capability name --
    callers don't need to change.
    """
    return {
        "ok": True,
        "zone_id": zone_id,
        "record_id": record_id,
        "value": value,
        "raw_response": "demo-stub-response",
        "note": "demo stub -- no real DNS change made.",
    }


# ── Public list endpoint ──────────────────────────────────────────────────────
@router.get("/capabilities")
async def list_capabilities_ep():
    """List registered capabilities (sanitized -- no fn references, no redaction keys)."""
    return {
        "broker_version": BROKER_VERSION,
        "count": len(broker.list_capabilities()),
        "capabilities": broker.list_capabilities(),
        "stats": broker.stats(),
    }


# ── Approval endpoints (admin only) ───────────────────────────────────────────
@router.get("/approvals/pending")
async def pending_approvals_ep(ok: bool = Depends(require_admin)):
    return {"pending": list_pending()}


@router.post("/approvals/{approval_id}")
async def approve_ep(approval_id: str, body: dict,
                     ok: bool = Depends(require_admin)):
    verdict = (body.get("verdict") or "").lower().strip()
    reason = body.get("reason") or ""
    if verdict not in ("approve", "deny"):
        raise HTTPException(400, "verdict must be 'approve' or 'deny'")

    # Look up approval first (so we can return 404/409 cleanly).
    appr = get_approval(approval_id)
    if appr is None:
        raise HTTPException(404, "unknown approval id")

    # If already resolved, return 409 with the winning verdict (idempotency).
    if appr.verdict is not None:
        raise HTTPException(409, {
            "detail": "already resolved",
            "approval_id": approval_id,
            "verdict": appr.verdict,
        })

    # Dave-only check (defensive -- broker already enforces actor side,
    # but we also gate the approver here).
    from brain_capabilities import DAVE_ONLY_RISKS
    if appr.risk in DAVE_ONLY_RISKS:
        # Phase 0: any admin can approve. Phase 4: require user:dave specifically.
        # For now we accept any admin JWT; document the lift in CLAUDE-HANDOFF.
        pass

    ok2, resolved = resolve_approval(approval_id, verdict, approver="user:admin",
                                     reason=reason)
    if not ok2:
        # Race: another verdict won, or id vanished between get and resolve.
        if resolved is not None:
            raise HTTPException(409, {
                "detail": "already resolved",
                "approval_id": approval_id,
                "verdict": resolved.verdict,
            })
        raise HTTPException(404, "unknown approval id")
    return {"ok": True, "approval_id": approval_id, "verdict": verdict}


# ── Admin smoke-test invoke (so we can exercise high-risk via curl) ──────────
@router.post("/capabilities/invoke")
async def invoke_capability_ep(body: dict, request: Request,
                               ok: bool = Depends(require_admin)):
    """Admin-only invocation endpoint for smoke testing.

    Body: {"name": "<cap.name>", "payload": {...}, "actor": "user:dave"}
    Returns the wrapped function's result, or a 4xx with broker error.

    Runs the broker.invoke() on a worker thread so the calling FastAPI
    coroutine doesn't block. Approval flow uses the global bus (no per-req
    SSE queue here) -- the UI must be listening on `/events` to see the
    approval_required event.
    """
    name = body.get("name", "")
    payload = body.get("payload") or {}
    actor = body.get("actor") or "user:admin"
    if not name:
        raise HTTPException(400, "name is required")
    if not isinstance(payload, dict):
        raise HTTPException(400, "payload must be a dict")

    import uuid as _uuid
    run_id = body.get("run_id") or _uuid.uuid4().hex[:12]
    result = {"_pending": True}
    error = {"_err": None}
    done = threading.Event()

    def _runner():
        try:
            result["value"] = broker.invoke(
                name, payload, actor=actor, run_id=run_id, pq=None,
            )
        except ApprovalDenied as e:
            error["_err"] = ("approval_denied", str(e))
        except ActorNotPermitted as e:
            error["_err"] = ("forbidden", str(e))
        except CapabilityNotFound as e:
            error["_err"] = ("not_found", str(e))
        except CapabilityFailed as e:
            error["_err"] = ("failed", str(e))
        except BrokerError as e:
            error["_err"] = ("broker_error", str(e))
        finally:
            done.set()

    t = threading.Thread(target=_runner, daemon=True)
    t.start()
    # Block here -- but cap with capability's approval timeout + execution timeout
    # (rough upper bound; broker enforces its own timeouts internally).
    cap = broker.get_capability(name)
    bound_s = (cap.approval_timeout_s + cap.timeout_s + 5) if cap else 60
    done.wait(timeout=bound_s)

    if not done.is_set():
        raise HTTPException(504, "invoke timed out at API layer")

    if error["_err"] is not None:
        kind, msg = error["_err"]
        codes = {"approval_denied": 403, "forbidden": 403,
                 "not_found": 404, "failed": 500, "broker_error": 500}
        raise HTTPException(codes.get(kind, 500), msg)

    return {
        "ok": True,
        "run_id": run_id,
        "result": result.get("value"),
    }
