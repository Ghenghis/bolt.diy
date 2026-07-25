"""brain_auth.py — JWT auth, admin management, key vault, token-bucket rate limiting.

R3 SECURITY FIX (2026-05-25): is_admin/require_admin now explicitly require
`role == 'admin'` claim in the JWT payload, not just signature validity.
Previously ANY signed JWT (including normal-user JWTs from brain_users.py)
was accepted by require_admin, allowing privilege escalation on every
admin-gated endpoint (vault, deploy, rollback, watchdog, memory, agent model,
user-admin CRUD, etc.).
"""
import hashlib, json, os, time, threading
from datetime import datetime, timedelta
from typing import Optional
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from brain_core import JWT_SECRET, VAULT_PATH, GITLAB_URL, ADMIN_EMAIL
from brain_db import get_db, log_event

try:
    import jwt
    _JWT_OK = True
except ImportError:
    _JWT_OK = False

security = HTTPBearer(auto_error=False)

# ── JWT ────────────────────────────────────────────────────────────────────────
def make_token(hours: int = 24) -> str:
    """Legacy admin-only token. Always encodes role='admin' because this helper
    is only called by admin_login() after successful admin_table password check.
    """
    if not _JWT_OK:
        return "no-jwt-lib"
    payload = {
        "sub": "admin",
        "role": "admin",
        "email": ADMIN_EMAIL,
        "exp": datetime.utcnow() + timedelta(hours=hours),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def verify_token(token: str) -> bool:
    """Signature/expiry validity check only. Does NOT check role.
    Use is_admin() for admin-role enforcement.
    """
    if not _JWT_OK:
        return True
    try:
        jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
        return True
    except Exception:
        return False


def _decode_claims(token: str) -> Optional[dict]:
    """Internal: decode JWT and return claims dict, or None if invalid/expired.
    Never logs or returns the raw token string. Does NOT trust the result for
    role checks — callers must verify role explicitly.
    """
    if not _JWT_OK or not token:
        return None
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
    except Exception:
        return None


def is_admin(creds: Optional[HTTPAuthorizationCredentials] = Depends(security)) -> bool:
    """Return True ONLY if the bearer token is a valid JWT with role=='admin'.
    R3 SECURITY FIX: previously returned True for any signed JWT, allowing
    normal-user tokens to pass admin gates.
    """
    if not creds or not creds.credentials:
        return False
    claims = _decode_claims(creds.credentials)
    if not claims:
        return False
    return claims.get("role") == "admin"


def require_admin(creds: Optional[HTTPAuthorizationCredentials] = Depends(security)) -> bool:
    """FastAPI dependency: raises 401 if no token, 403 if token lacks role=admin.
    R3 SECURITY FIX: explicit role check prevents privilege escalation.
    """
    if not creds or not creds.credentials:
        raise HTTPException(status_code=401, detail="Admin token required")
    claims = _decode_claims(creds.credentials)
    if not claims:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    if claims.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Insufficient privileges (role!=admin)")
    return True


# ── Admin login ────────────────────────────────────────────────────────────────
def admin_login(password: str) -> dict:
    db = get_db()
    row = db.execute(
        "SELECT password_hash,email FROM admin_table WHERE id=1").fetchone()
    db.close()
    if not row:
        raise HTTPException(status_code=401, detail="No admin configured")
    pw_hash = hashlib.sha256(password.encode()).hexdigest()
    if pw_hash != row["password_hash"]:
        log_event("admin_login_fail", "bad password")
        raise HTTPException(status_code=401, detail="Invalid password")
    log_event("admin_login", "ok")
    return {"token": make_token(), "email": row["email"], "role": "admin"}


def admin_change_password(new_pw: str):
    if len(new_pw) < 8:
        raise HTTPException(status_code=400, detail="Password too short (min 8)")
    db = get_db()
    db.execute("UPDATE admin_table SET password_hash=? WHERE id=1",
               (hashlib.sha256(new_pw.encode()).hexdigest(),))
    db.commit(); db.close()


# ── Key vault ──────────────────────────────────────────────────────────────────
def vault_read() -> dict:
    try:
        with open(VAULT_PATH) as f:
            return json.load(f)
    except Exception:
        return {}

def vault_write(data: dict):
    with open(VAULT_PATH, "w") as f:
        json.dump(data, f, indent=2)

def vault_init():
    if not os.path.exists(VAULT_PATH):
        vault_write({
            "openrouter_key": "", "gitlab_token": "",
            "gitlab_url": GITLAB_URL, "huggingface_token": "",
            "anthropic_key": "", "notes": ""
        })

vault_init()


def vault_masked() -> dict:
    v = vault_read()
    return {k: ("*" * 8 if v.get(k) else "") if k != "notes" else v.get(k, "")
            for k in v}


# ── Token-bucket rate limiter (per IP, in-memory) ─────────────────────────────
_buckets: dict = {}
_bucket_lock = threading.Lock()
RATE_LIMIT_RPS = 10        # requests per second per IP
RATE_LIMIT_BURST = 20      # burst capacity


def check_rate_limit(client_ip: str) -> bool:
    """Return True if request is allowed, False if rate-limited."""
    now = time.monotonic()
    with _bucket_lock:
        if client_ip not in _buckets:
            _buckets[client_ip] = {"tokens": RATE_LIMIT_BURST, "ts": now}
        b = _buckets[client_ip]
        elapsed = now - b["ts"]
        b["tokens"] = min(RATE_LIMIT_BURST, b["tokens"] + elapsed * RATE_LIMIT_RPS)
        b["ts"] = now
        if b["tokens"] >= 1:
            b["tokens"] -= 1
            return True
        return False
