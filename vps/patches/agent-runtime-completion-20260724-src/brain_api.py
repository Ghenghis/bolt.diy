"""brain_api.py — FastAPI: 20+ endpoints, SSE /stream, /events bus, /tools, /memory."""
import hmac
import json, queue, threading, uuid, os, re
from typing import Optional
from datetime import datetime
from fastapi import FastAPI, WebSocket, Depends, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from brain_core import (
    WORKSPACE, PUBLIC_DIR, HEAVY, FAST, _agent_status, _pqueues, _event_bus,
    is_website_change, _agent_models, INTERNAL_EXEC_TOKEN,
)
from brain_db import (
    get_db, log_event, pages_list, page_create, page_update,
    page_delete, mem_set, mem_get, mem_search, recent_builds,
)
from brain_auth import (
    is_admin, require_admin, admin_login, admin_change_password,
    vault_read, vault_write, vault_masked, check_rate_limit,
)
from brain_users import (
    init_users_table, user_login, user_register,
    admin_list_users, admin_create_user, admin_reset_password,
    admin_change_role, admin_delete_user, get_user_from_token,
    user_change_password,
)
from brain_db_api import (
    router as db_api_router,
    init_db_api_tables,
    require_authenticated_user,
    require_admin_user,
    create_project_record,
    resolve_owned_project,
)
from brain_events import (
    emit, agent_set, agent_reset_all, new_req_queue, close_req_queue,
    bus_subscribe, bus_unsubscribe, sse, sse_start, sse_end,
)
from brain_llm import llm_fast
from brain_skills import skills_status, get_tools
from brain_tools import git_log, git_rollback, TOOLS
from brain_watchdog import full_status, start_monitor
from brain_graph import invoke, quick_reply
# Capability broker (Phase 0 minimal kernel)
# Spec: docs/audit-2026-05-24/wave2-handoffs/05-CAPABILITY-BROKER-SPEC.md
# Import side-effect registers the Phase-0 demo capabilities.
from brain_capabilities_api import router as broker_api_router

# Project + location memory layer (Phase A)
# Spec: docs/audit-2026-05-24/wave2-handoffs/11-PROJECT-LOCATION-MEMORY-SPEC.md
# Read-only endpoints under /api/memory/*. Write capabilities registered via
# brain_memory_capabilities import side-effect (broker-gated). Fails gracefully
# if Postgres / broker is not yet available; READ endpoints return 503.
try:
    from brain_memory_api import router as memory_api_router
    import brain_memory_capabilities  # noqa: F401  side-effect: registers caps
    _MEMORY_LAYER_OK = True
except Exception as _mem_err:
    memory_api_router = None  # type: ignore
    _MEMORY_LAYER_OK = False
    import sys as _sys
    _sys.stderr.write(f"[brain_api] memory layer disabled: {type(_mem_err).__name__}: {_mem_err}\n")

# Hermes bridge (Wave 5 Batch C).
# Spec: docs/audit-2026-05-24/wave2-handoffs/06-HERMES-BRIDGE-SPEC.md
# Import side-effect registers 6 hermes.* capabilities with the broker.
# Bridge is gated by BRAIN_HERMES_ENABLED env var (default 0); until enabled,
# modules import cleanly but every public method short-circuits with
# HermesDisabled. Production-safe by default.
try:
    import brain_hermes  # noqa: F401  side-effect: registers hermes.* caps
    _HERMES_BRIDGE_OK = True
except Exception as _hermes_err:
    _HERMES_BRIDGE_OK = False
    import sys as _sys
    _sys.stderr.write(f"[brain_api] hermes bridge disabled: {type(_hermes_err).__name__}: {_hermes_err}\n")

# Playwright visual-testing primitive (Wave 7 Phase 1).
# Spec: docs/audit-2026-05-24/wave2-handoffs/16-PLAYWRIGHT-HERMES-VISUAL-E2E.md
# Import side-effect registers 6 playwright.* capabilities with the broker.
# Routes mounted at /api/playwright/* (admin JWT required).
try:
    import brain_playwright_capabilities  # noqa: F401  side-effect: registers caps
    from brain_playwright_api import router as playwright_api_router
    _PLAYWRIGHT_OK = True
except Exception as _pw_err:
    playwright_api_router = None  # type: ignore
    _PLAYWRIGHT_OK = False
    import sys as _sys
    _sys.stderr.write(f"[brain_api] playwright disabled: {type(_pw_err).__name__}: {_pw_err}\n")

# Memory ingest pipeline (Phase B)
# Spec: docs/audit-2026-05-24/wave2-handoffs/11-PROJECT-LOCATION-MEMORY-SPEC.md §2
# Adds chat scanner + /api/memory/edits (auto-commit hook) + backfill seeder.
# Imports must come AFTER brain_memory_api so the capability decorators have
# already registered the memory.project.* caps by the time the ingest module
# tries to invoke them.
_safe_scan_chat = None  # type: ignore
try:
    from brain_memory_ingest import safe_scan_chat as _safe_scan_chat
    from brain_memory_ingest_api import router as memory_ingest_router
    _MEMORY_INGEST_OK = True
except Exception as _ing_err:
    memory_ingest_router = None  # type: ignore
    _MEMORY_INGEST_OK = False
    import sys as _sys
    _sys.stderr.write(f"[brain_api] memory ingest disabled: {type(_ing_err).__name__}: {_ing_err}\n")

# brain_imports_capabilities side-effect (Spec 13 — GitHub repo import).
# Phase C wire-up 2026-05-25. Backend caps register at import time; pipeline
# stays flag-OFF until BRAIN_HERMES_ENABLED=1.
try:
    from brain_imports_api import router as imports_router
    import brain_imports_capabilities  # noqa: F401  side-effect: registers 14 caps
    _IMPORTS_OK = True
except Exception as _imp_err:
    imports_router = None  # type: ignore
    _IMPORTS_OK = False
    import sys as _sys
    _sys.stderr.write(f"[brain_api] imports disabled: {type(_imp_err).__name__}: {_imp_err}\n")

# brain_browser_capabilities side-effect (Wave 6 — Browser engines Phase 1).
# Phase B wire-up 2026-05-25. 3 caps register (external_proxy + list_engines +
# history_clear). external_proxy is destructive+actor_restricted=["user:dave"].
try:
    from brain_browser_api import router as browser_router
    import brain_browser_capabilities  # noqa: F401  side-effect: registers 3 caps
    _BROWSER_OK = True
except Exception as _brw_err:
    browser_router = None  # type: ignore
    _BROWSER_OK = False
    import sys as _sys
    _sys.stderr.write(f"[brain_api] browser disabled: {type(_brw_err).__name__}: {_brw_err}\n")

# brain_verifier_api side-effect (Wave 7 Phase 3 — Hermes Verifier wire-up).
try:
    from brain_verifier_api import router as verifier_router
    _VERIFIER_OK = True
except Exception as _ver_err:
    verifier_router = None  # type: ignore
    _VERIFIER_OK = False
    import sys as _sys
    _sys.stderr.write(f"[brain_api] verifier disabled: {type(_ver_err).__name__}: {_ver_err}\n")

# brain_zeroclaw_capabilities side-effect (Wave-ZeroClaw-Integration Phase 3-4).
# Registers 4 zeroclaw.* capabilities (health/research/audit/problem_solve).
# All caps return {ok:False,reason:"flag_off"} until BRAIN_ZEROCLAW_ENABLED=1.
# Routes mounted at /zeroclaw/* (mostly admin-gated; /zeroclaw/health is public).
try:
    from brain_zeroclaw_api import router as zeroclaw_router
    import brain_zeroclaw_capabilities  # noqa: F401  side-effect: registers 4 caps
    _ZEROCLAW_OK = True
except Exception as _zc_err:
    zeroclaw_router = None  # type: ignore
    _ZEROCLAW_OK = False
    import sys as _sys
    _sys.stderr.write(f"[brain_api] zeroclaw disabled: {type(_zc_err).__name__}: {_zc_err}\n")

# brain_team_discussions_capabilities side-effect (Wave-ZeroClaw-Integration Phase 5).
# Registers 5 team.discussion.* capabilities (create/post/invite/handoff/close).
# Backed by Postgres team.discussions + team.discussion_messages tables.
# Routes mounted at /team/* (admin JWT required for writes; /team/.../stream public).
try:
    from brain_team_discussions_api import router as team_router
    import brain_team_discussions_capabilities  # noqa: F401  side-effect: registers 5 caps
    _TEAM_OK = True
except Exception as _team_err:
    team_router = None  # type: ignore
    _TEAM_OK = False
    import sys as _sys
    _sys.stderr.write(f"[brain_api] team_discussions disabled: {type(_team_err).__name__}: {_team_err}\n")

# Authenticated chat attachments.
try:
    from brain_uploads_api import router as uploads_router
    _UPLOADS_OK = True
except Exception as _uploads_err:
    uploads_router = None  # type: ignore
    _UPLOADS_OK = False
    import sys as _sys
    _sys.stderr.write(f"[brain_api] uploads disabled: {type(_uploads_err).__name__}: {_uploads_err}\n")

# Authenticated browser-audio transcription.
try:
    from brain_transcribe_api import router as transcribe_router
    _TRANSCRIBE_OK = True
except Exception as _transcribe_err:
    transcribe_router = None  # type: ignore
    _TRANSCRIBE_OK = False
    import sys as _sys
    _sys.stderr.write(f"[brain_api] transcription disabled: {type(_transcribe_err).__name__}: {_transcribe_err}\n")

app = FastAPI(title="DaveAI Brain", version="4.0.0")
app.add_middleware(CORSMiddleware,
                   allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.include_router(db_api_router)
app.include_router(broker_api_router)
if _MEMORY_LAYER_OK and memory_api_router is not None:
    app.include_router(memory_api_router)
if _PLAYWRIGHT_OK and playwright_api_router is not None:
    app.include_router(playwright_api_router)
if _MEMORY_INGEST_OK and memory_ingest_router is not None:
    app.include_router(memory_ingest_router)
if _IMPORTS_OK and imports_router is not None:
    app.include_router(imports_router)
if _BROWSER_OK and browser_router is not None:
    app.include_router(browser_router)
if _VERIFIER_OK and verifier_router is not None:
    app.include_router(verifier_router)
if _ZEROCLAW_OK and zeroclaw_router is not None:
    app.include_router(zeroclaw_router)
if _TEAM_OK and team_router is not None:
    app.include_router(team_router)
if _UPLOADS_OK and uploads_router is not None:
    app.include_router(uploads_router)
if _TRANSCRIBE_OK and transcribe_router is not None:
    app.include_router(transcribe_router)

_execution_security = HTTPBearer(auto_error=False)
_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}


def require_execution_actor(
    request: Request,
    creds: Optional[HTTPAuthorizationCredentials] = Depends(_execution_security),
) -> dict:
    """Authenticate a browser user or DaveAI's loopback-only tool proxy.

    The internal credential is derived server-side and accepted only when the
    TCP peer is loopback. It is never returned to the frontend.
    """
    peer = request.client.host if request.client else ""
    supplied = request.headers.get("X-DaveAI-Internal", "")
    if (
        peer in _LOOPBACK_HOSTS
        and supplied
        and hmac.compare_digest(supplied, INTERNAL_EXEC_TOKEN)
    ):
        return {
            "user_id": 0,
            "email": "internal@daveai.local",
            "role": "admin",
            "internal": True,
        }
    if not creds or not creds.credentials:
        raise HTTPException(status_code=401, detail="Authentication required")
    user = get_user_from_token(creds.credentials)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return user


def require_execution_admin(
    actor: dict = Depends(require_execution_actor),
) -> dict:
    """Restrict global workspace/tool operations to admins or DaveAI itself."""
    if not actor.get("internal") and actor.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin execution access required")
    return actor


def _project_name_from_request(body: dict, message: str) -> str:
    explicit = " ".join(str(body.get("project_name") or "").split())
    if explicit:
        return explicit[:80]
    match = re.search(
        r"\b(?:called|named)\s+[\"']?([a-z0-9][a-z0-9 _-]{1,60})",
        message,
        re.I,
    )
    if match:
        return match.group(1).strip(" \"'.,")[:80]
    return f"DaveAI Project {datetime.now().strftime('%Y-%m-%d %H%M')}"


def _body_project_id(body: dict, ui_context: dict) -> Optional[int]:
    raw = body.get("project_id") or ui_context.get("project_id")
    if raw in (None, ""):
        return None
    text = str(raw).strip()
    if text.startswith("db-"):
        text = text[3:]
    if not text.isdigit():
        raise HTTPException(400, "project_id must identify a saved DaveAI project")
    return int(text)


def _internal_workspace(body: dict, actor: dict) -> Optional[str]:
    """Honor workspace overrides only from the loopback-authenticated agent."""
    if not actor.get("internal"):
        return None
    value = str(body.get("workspace") or "").strip()
    return value or None


_VALID_REQUESTED_AGENTS = {
    "auto", "narrator", "supervisor", "coder", "asset", "qa"
}


def _requested_agent(body: dict) -> str:
    requested = str(body.get("agent") or "auto").strip().lower()
    if requested not in _VALID_REQUESTED_AGENTS:
        raise HTTPException(400, f"Unknown agent selection: {requested[:40]}")
    return requested

AZURE_ENGLISH_VOICES = {
    "en-GB-MaisieNeural", "en-GB-SoniaNeural", "en-GB-RyanNeural", "en-GB-LibbyNeural",
    "en-GB-AbbiNeural", "en-GB-AlfieNeural", "en-GB-BellaNeural", "en-GB-ElliotNeural",
    "en-GB-EthanNeural", "en-GB-HollieNeural", "en-GB-NoahNeural", "en-GB-OliverNeural",
    "en-GB-OliviaNeural", "en-GB-ThomasNeural", "en-GB-MiaNeural", "en-US-AvaNeural",
    "en-US-AndrewNeural", "en-US-EmmaNeural", "en-US-BrianNeural", "en-US-JennyNeural",
    "en-US-GuyNeural", "en-US-AriaNeural", "en-US-DavisNeural", "en-US-AmberNeural",
    "en-US-AnaNeural", "en-US-AshleyNeural", "en-US-BrandonNeural", "en-US-ChristopherNeural",
    "en-US-CoraNeural", "en-US-ElizabethNeural", "en-US-EricNeural", "en-US-JacobNeural",
    "en-US-JaneNeural", "en-US-JasonNeural", "en-US-MichelleNeural", "en-US-MonicaNeural",
    "en-US-NancyNeural", "en-US-RogerNeural", "en-US-RyanNeural", "en-US-SaraNeural",
    "en-US-SteffanNeural", "en-US-TonyNeural", "en-US-AvaMultilingualNeural",
    "en-US-AndrewMultilingualNeural", "en-US-EmmaMultilingualNeural", "en-US-BrianMultilingualNeural",
    "en-US-RyanMultilingualNeural", "en-US-AdamMultilingualNeural", "en-US-AlloyMultilingualNeural",
    "en-US-EchoMultilingualNeural", "en-US-FableMultilingualNeural", "en-US-NovaMultilingualNeural",
    "en-US-OnyxMultilingualNeural", "en-US-ShimmerMultilingualNeural", "en-US-BlueNeural",
    "en-US-KaiNeural", "en-US-LunaNeural", "en-AU-NatashaNeural", "en-AU-WilliamNeural",
    "en-AU-AnnetteNeural", "en-AU-CarlyNeural", "en-AU-DarrenNeural", "en-AU-DuncanNeural",
    "en-AU-ElsieNeural", "en-AU-FreyaNeural", "en-AU-JoanneNeural", "en-AU-KenNeural",
    "en-AU-KimNeural", "en-AU-NeilNeural", "en-AU-TimNeural", "en-AU-TinaNeural",
    "en-CA-ClaraNeural", "en-CA-LiamNeural", "en-IE-ConnorNeural", "en-IE-EmilyNeural",
    "en-IN-NeerjaNeural", "en-IN-PrabhatNeural", "en-IN-AaravNeural", "en-IN-AashiNeural",
    "en-IN-AnanyaNeural", "en-IN-KavyaNeural", "en-IN-KunalNeural", "en-IN-RehaanNeural",
    "en-NZ-MitchellNeural", "en-NZ-MollyNeural", "en-SG-LunaNeural", "en-SG-WayneNeural",
    "en-ZA-LeahNeural", "en-ZA-LukeNeural", "en-HK-SamNeural", "en-HK-YanNeural",
    "en-KE-AsiliaNeural", "en-KE-ChilembaNeural", "en-NG-AbeoNeural", "en-NG-EzinneNeural",
    "en-PH-JamesNeural", "en-PH-RosaNeural", "en-TZ-ElimuNeural", "en-TZ-ImaniNeural",
}


def _azure_speech_config() -> tuple[str, str]:
    def _read_env_file_value(names: tuple[str, ...]) -> str:
        paths = (
            "/etc/daveai/keys.env",
            "/opt/agent-brain/.env",
            "/opt/kilocode/.env",
            "/opt/data/.env",
        )
        for path in paths:
            try:
                with open(path, "r", encoding="utf-8") as f:
                    for raw in f:
                        line = raw.strip()
                        if not line or line.startswith("#") or "=" not in line:
                            continue
                        name, value = line.split("=", 1)
                        if name.strip() in names and value.strip():
                            return value.strip().strip('"').strip("'")
            except OSError:
                continue
        return ""

    key = (
        os.getenv("AZURE_SPEECH_KEY")
        or os.getenv("AZURE_TTS_KEY")
        or os.getenv("AZURE_API_KEY")
        or os.getenv("AZURE_SPEECH_API_KEY")
        or _read_env_file_value(("AZURE_SPEECH_KEY", "AZURE_TTS_KEY", "AZURE_API_KEY", "AZURE_SPEECH_API_KEY", "Azure_Key"))
    )
    region = (
        os.getenv("AZURE_SPEECH_REGION")
        or os.getenv("AZURE_TTS_REGION")
        or os.getenv("AZURE_REGION")
        or _read_env_file_value(("AZURE_SPEECH_REGION", "AZURE_TTS_REGION", "AZURE_REGION"))
        or "westus"
    )
    if not key:
        raise HTTPException(503, "Azure Speech key is not configured")
    if not region:
        raise HTTPException(503, "Azure Speech region is not configured")
    return key, region


def _ssml_escape(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def _natural_tts_rate(value) -> float:
    """Slightly slow DaveAI speech so Azure reads like a person, not a dump."""
    try:
        requested = float(value)
    except Exception:
        requested = 1.0
    return max(0.5, min(1.4, requested * 0.94))


def _natural_ssml_text(value: str, max_chars: int = 2000) -> str:
    """Escape text, then add short SSML pauses at natural punctuation."""
    raw = re.sub(r"\s+", " ", str(value or "").strip())[:max_chars]
    safe = _ssml_escape(raw)
    safe = re.sub(r"([.!?])\s+", r'\1<break time="230ms"/>', safe)
    safe = re.sub(r"([;:])\s+", r'\1<break time="160ms"/>', safe)
    safe = re.sub(r"(,)\s+", r'\1<break time="90ms"/>', safe)
    return safe


@app.get("/voices")
@app.get("/api/voices")
async def azure_voices_ep():
    """Approved DaveAI voice catalog: English Azure Neural voices only."""
    voices = sorted(AZURE_ENGLISH_VOICES)
    return {
        "provider": "azure",
        "default": "en-GB-MaisieNeural",
        "count": len(voices),
        "voices": voices,
    }

# ── Rate-limit middleware ──────────────────────────────────────────────────────
# Separate strict bucket for admin login to prevent brute-force attacks
_admin_login_attempts: dict = {}
_admin_login_lock = threading.Lock()
_ADMIN_MAX_ATTEMPTS = 5       # per window
_ADMIN_WINDOW_SECONDS = 300   # 5-minute window


def _check_admin_rate_limit(ip: str) -> bool:
    """Return True if login attempt is allowed (max 5 per 5 minutes per IP)."""
    import time as _time
    now = _time.monotonic()
    with _admin_login_lock:
        rec = _admin_login_attempts.get(ip, {"count": 0, "window_start": now})
        # Reset window if expired
        if now - rec["window_start"] > _ADMIN_WINDOW_SECONDS:
            rec = {"count": 0, "window_start": now}
        rec["count"] += 1
        _admin_login_attempts[ip] = rec
        return rec["count"] <= _ADMIN_MAX_ATTEMPTS


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    from fastapi.responses import JSONResponse
    ip = request.client.host if request.client else "unknown"
    # Strict rate limit for admin login endpoint
    if request.url.path == "/admin/login" and request.method == "POST":
        if not _check_admin_rate_limit(ip):
            log_event("admin_login_ratelimit", ip)
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many login attempts. Try again in 5 minutes."}
            )
    # General rate limit for streaming endpoints
    if request.url.path in ("/stream", "/chat", "/build"):
        if not check_rate_limit(ip):
            return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded"})
    return await call_next(request)

# ── /chat (blocking) ───────────────────────────────────────────────────────────
@app.post("/chat")
async def chat(body: dict, user: dict = Depends(require_authenticated_user)):
    import asyncio
    msg = body.get("message", "")
    requested_agent = _requested_agent(body)
    ui_context = body.get("ui_context") if isinstance(body.get("ui_context"), dict) else {}
    log_event("chat", msg[:100])
    needs_build = is_website_change(msg)
    fn = invoke if needs_build else quick_reply
    project = None
    workspace_path = None
    if needs_build:
        requested_project_id = _body_project_id(body, ui_context)
        if requested_project_id is not None:
            project = resolve_owned_project(
                requested_project_id,
                user,
                ensure_workspace=True,
            )
        else:
            project = create_project_record(
                user,
                _project_name_from_request(body, msg),
                category=str(body.get("project_category") or "web")[:30],
                status="draft",
            )
        workspace_path = project["workspace_path"]
        ui_context = {
            **ui_context,
            "project_id": project["id"],
            "project_name": project["name"],
            "preview_url": project.get("preview_url") or project.get("url") or "",
        }
    try:
        loop = asyncio.get_event_loop()
        if fn is quick_reply:
            from functools import partial
            return await asyncio.wait_for(
                loop.run_in_executor(
                    None,
                    partial(
                        fn,
                        msg,
                        None,
                        history=None,
                        session_id="",
                        ui_context=ui_context,
                        requested_agent=requested_agent,
                    ),
                ),
                timeout=600,
            )
        from functools import partial
        result = await asyncio.wait_for(
            loop.run_in_executor(
                None,
                partial(
                    fn,
                    msg,
                    None,
                    history=None,
                    session_id="",
                    ui_context=ui_context,
                    actor=f"user:{user['user_id']}",
                    workspace_path=workspace_path,
                    project_id=project["id"] if project else None,
                    requested_agent=requested_agent,
                ),
            ),
            timeout=600,
        )
        if project:
            result["project"] = {
                "id": project["id"],
                "name": project["name"],
                "preview_url": project.get("preview_url") or project.get("url") or "",
            }
        return result
    except asyncio.TimeoutError:
        return {"response": "Request timed out. Try a simpler request.", "error": True}

# ── /stream  (primary SSE endpoint) ───────────────────────────────────────────
@app.post("/stream")
async def stream_chat(
    body: dict,
    user: dict = Depends(require_authenticated_user),
):
    msg = body.get("message", "")
    requested_agent = _requested_agent(body)
    ui_context = body.get("ui_context") if isinstance(body.get("ui_context"), dict) else {}
    # Session + user metadata, used by the memory ingest scanner.
    session_id = (body.get("session_id") or body.get("sid")
                  or body.get("conversation_id") or "")
    user_id = user["user_id"]
    actor = f"user:{user_id}"
    needs_build = is_website_change(msg)
    project = None
    workspace_path = None
    if needs_build:
        requested_project_id = _body_project_id(body, ui_context)
        if requested_project_id is not None:
            project = resolve_owned_project(
                requested_project_id,
                user,
                ensure_workspace=True,
            )
        else:
            project = create_project_record(
                user,
                _project_name_from_request(body, msg),
                category=str(body.get("project_category") or "web")[:30],
                status="draft",
            )
        workspace_path = project["workspace_path"]
        ui_context = {
            **ui_context,
            "project_id": project["id"],
            "project_name": project["name"],
            "preview_url": project.get("preview_url") or project.get("url") or "",
        }
    # ── Session memory pre-load (restored Wave 1g — 2026-05-25) ─────────────
    # Phase B-2 patch (Wave 4B) accidentally removed chat_load_history /
    # chat_save_turn. Without these, DaveAI lost same-session recall in prod.
    # Re-wired here without altering the _safe_scan_chat ingest path below.
    history = []
    try:
        from brain_db_api import chat_load_history, chat_save_turn
        if session_id:
            history = chat_load_history(session_id, limit=30,
                                         current_user_msg=msg,
                                        max_chars=320_000) or []
    except Exception as _hist_err:
        import logging
        logging.getLogger("stream").warning(
            f"chat_load_history error: {_hist_err}")
        chat_save_turn = None  # type: ignore
    req_id = str(uuid.uuid4())[:8]
    pq = new_req_queue(req_id)
    if project:
        emit(
            pq,
            "project_ready",
            agent="supervisor",
            phase="workspace",
            msg=f"Project workspace ready: {project['name']}",
            progress=2,
            project_id=project["id"],
            project_name=project["name"],
            project_category=project.get("category") or "web",
            preview_url=project.get("preview_url") or project.get("url") or "",
            project_status=project.get("status") or "draft",
        )
    log_event("stream",
              f"sid={(session_id or '')[:8]} hist={len(history)} {msg[:80]}")

    # Persist user turn BEFORE running the LLM so it's durable even on crash.
    try:
        if session_id and 'chat_save_turn' in locals() and chat_save_turn:
            chat_save_turn(
                session_id,
                user_id,
                "user",
                msg,
                agent=requested_agent,
            )
    except Exception as _save_err:
        import logging
        logging.getLogger("stream").warning(
            f"chat_save_turn(user) error: {_save_err}")

    def _run():
        import logging
        _log = logging.getLogger("stream")
        result = None
        try:
            fn = invoke if needs_build else quick_reply
            _log.info(f"Stream starting: fn={fn.__name__}, "
                      f"sid={(session_id or '')[:8]}, "
                      f"hist={len(history)}, msg={msg[:80]}")
            if fn is quick_reply:
                result = fn(msg, pq, history=history, session_id=session_id,
                            ui_context=ui_context,
                            requested_agent=requested_agent)
            else:
                result = fn(msg, pq, history=history, session_id=session_id,
                            ui_context=ui_context, actor=actor,
                            workspace_path=workspace_path,
                            project_id=project["id"] if project else None,
                            requested_agent=requested_agent)
            _log.info(f"Stream done: {str(result)[:120]}")
        except Exception as e:
            _log.error(f"Stream error: {e}", exc_info=True)
            emit(pq, "error", msg=str(e), progress=0)
        finally:
            # ── Save assistant turn (restored Wave 1g — 2026-05-25) ──────
            # Sibling to the memory ingest scanner. Failure here MUST NOT
            # block SSE close or the scanner that follows.
            try:
                if session_id and isinstance(result, dict):
                    asst_text = (result.get("response")
                                 or result.get("text") or "")
                    if asst_text:
                        try:
                            from brain_db_api import chat_save_turn as _cst
                            _agent_name = requested_agent
                            _cst(session_id, user_id, "ai", str(asst_text),
                                 agent=_agent_name,
                                 model=str(result.get("model", "") or ""))
                        except Exception as _save_err:
                            _log.warning(
                                f"chat_save_turn(ai) error: {_save_err}")
            except Exception as _ai_save_outer:
                _log.warning(
                    f"chat_save_turn(ai) outer error: {_ai_save_outer}")
            # ── Memory ingest (Phase B Path 1: chat scanner) ───────────────
            # Scan the user message AND the assistant response for project
            # mentions. Never block SSE close even on failure.
            try:
                if _safe_scan_chat is not None and session_id:
                    scan_text = msg
                    if isinstance(result, dict):
                        resp_text = result.get("response") or ""
                        if resp_text:
                            scan_text = (msg or "") + "\n\n" + str(resp_text)
                    _safe_scan_chat(text=scan_text,
                                     session_id=session_id,
                                     actor=actor,
                                     user_id=user_id)
            except Exception as _scan_err:
                _log.warning(f"memory scan error: {_scan_err}")
            pq.put(None)

    threading.Thread(target=_run, daemon=True).start()

    def _events():
        yield sse_start(req_id)
        while True:
            try:
                item = pq.get(timeout=600)
                if item is None:
                    yield sse_end(); break
                yield sse(item)
            except Exception:
                yield sse_end(); break
        close_req_queue(req_id)

    return StreamingResponse(_events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache",
                                      "X-Accel-Buffering": "no"})

# ── /build (alias for /stream with build metadata) ────────────────────────────
@app.post("/build")
async def build_ep(
    body: dict,
    user: dict = Depends(require_authenticated_user),
):
    return await stream_chat(body, user)

# ── /quick ─────────────────────────────────────────────────────────────────────
@app.post("/quick")
async def quick_ep(
    body: dict,
    _user: dict = Depends(require_authenticated_user),
):
    resp = llm_fast(body.get("message", ""),
                    "You are DaveAI assistant. Answer helpfully and concisely.")
    return {"response": resp, "commit": "", "plan": ""}

# ── /agents/status ─────────────────────────────────────────────────────────────
@app.get("/agents/status")
async def agents_status(
    _user: dict = Depends(require_authenticated_user),
):
    return {"agents": _agent_status, "ts": datetime.now().isoformat()}

# ── /agent/stop — signal all running agents to stop ───────────────────────────
@app.post("/agent/stop")
async def agent_stop(
    _admin: dict = Depends(require_admin_user),
):
    """Terminate all active SSE streams and reset agent status to idle.
    The running LangGraph thread is daemon-mode and will be abandoned (it
    can't be killed mid-tool-call, but it will stop emitting events)."""
    stopped = 0
    # Close all open per-request queues — SSE generators will receive None and exit
    req_ids = list(_pqueues.keys())
    for req_id in req_ids:
        close_req_queue(req_id)
        stopped += 1
    # Reset all agent statuses to idle
    agent_reset_all()
    log_event("agent_stop", f"stopped {stopped} stream(s)")
    return {"status": "stopped", "streams_closed": stopped}

# ── /agents/{role}/model ───────────────────────────────────────────────────────
@app.post("/agents/{role}/model")
async def set_agent_model(role: str, request: Request, ok: bool = Depends(require_admin)):
    """Override the LLM model for a specific agent role at runtime."""
    body = await request.json()
    valid_roles = {"supervisor", "coder", "asset", "qa"}
    if role not in valid_roles:
        raise HTTPException(400, f"Unknown role: {role}")
    model = body.get("model", "").strip()
    if not model:
        raise HTTPException(400, "model is required")
    _agent_models[role] = model
    _agent_status[role] = _agent_status.get(role, {}) | {"model": model}
    log_event("agent_model", f"{role} → {model}")
    return {"status": "ok", "role": role, "model": model}

# ── /admin ─────────────────────────────────────────────────────────────────────
@app.post("/admin/login")
async def admin_login_ep(body: dict):
    email = body.get("email", "")
    password = body.get("password", "")
    # Try multi-user login first if email provided
    if email:
        try:
            result = user_login(email, password)
            if "error" not in result:
                return result
        except Exception:
            pass
    # Legacy: password-only admin login (checks admin_table)
    return admin_login(password)

@app.post("/admin/password")
async def change_pw_ep(body: dict, ok: bool = Depends(require_admin)):
    admin_change_password(body.get("password", ""))
    return {"status": "ok"}

# ── Multi-user Auth ───────────────────────────────────────────────────────────
@app.post("/auth/login")
async def auth_login_ep(body: dict):
    email = body.get("email", "")
    password = body.get("password", "")
    if not email or not password:
        raise HTTPException(400, "Email and password required")
    result = user_login(email, password)
    if "error" in result:
        raise HTTPException(401, detail=result["error"])
    log_event("auth_login", email)
    return result

@app.post("/auth/register")
async def auth_register_ep(body: dict):
    email = body.get("email", "")
    password = body.get("password", "")
    display_name = body.get("display_name", "")
    if not email or not password:
        raise HTTPException(400, "Email and password required")
    result = user_register(email, password, display_name)
    if "error" in result:
        raise HTTPException(400, detail=result["error"])
    log_event("auth_register", email)
    return result

@app.get("/admin/users")
async def admin_users_ep(ok: bool = Depends(require_admin)):
    return {"users": admin_list_users()}

@app.post("/admin/users")
async def admin_create_user_ep(body: dict, ok: bool = Depends(require_admin)):
    result = admin_create_user(
        body.get("email", ""), body.get("password", ""),
        body.get("display_name", ""), body.get("role", "user"))
    if "error" in result:
        raise HTTPException(400, detail=result["error"])
    return result

@app.post("/admin/users/{user_id}/reset-password")
async def admin_reset_pw_ep(user_id: int, body: dict, ok: bool = Depends(require_admin)):
    result = admin_reset_password(user_id, body.get("password", ""))
    if "error" in result:
        raise HTTPException(400, detail=result["error"])
    return result

@app.post("/admin/users/{user_id}/role")
async def admin_role_ep(user_id: int, body: dict, ok: bool = Depends(require_admin)):
    result = admin_change_role(user_id, body.get("role", "user"))
    if "error" in result:
        raise HTTPException(400, detail=result["error"])
    return result

@app.delete("/admin/users/{user_id}")
async def admin_delete_user_ep(user_id: int, request: Request, ok: bool = Depends(require_admin)):
    # Get admin user_id from token
    auth_header = request.headers.get("authorization", "")
    token = auth_header.replace("Bearer ", "") if auth_header else ""
    admin_info = get_user_from_token(token)
    admin_uid = admin_info["user_id"] if admin_info else 0
    result = admin_delete_user(user_id, admin_uid)
    if "error" in result:
        raise HTTPException(400, detail=result["error"])
    return result

# ── /vault ─────────────────────────────────────────────────────────────────────
@app.get("/vault")
async def get_vault_ep(ok: bool = Depends(require_admin)):
    return vault_masked()

@app.post("/vault")
async def set_vault_ep(body: dict, ok: bool = Depends(require_admin)):
    current = vault_read()
    current.update(body)
    vault_write(current)
    return {"status": "ok"}

# ── /pages ─────────────────────────────────────────────────────────────────────
@app.get("/pages")
async def list_pages_ep(
    site: str = "main",
    _user: dict = Depends(require_authenticated_user),
):
    return {"pages": pages_list(site)}

@app.post("/pages")
async def create_page_ep(
    body: dict,
    _admin: dict = Depends(require_admin_user),
):
    page = page_create(body.get("name", "New Page"),
                       body.get("site", "main"),
                       body.get("template", "blank"))
    log_event("page_created", f"{page['site']}/{page['name']}")
    return page

@app.put("/pages/{page_id}")
async def update_page_ep(
    page_id: str,
    body: dict,
    _admin: dict = Depends(require_admin_user),
):
    page_update(page_id, name=body.get("name"), content=body.get("content"))
    return {"status": "ok"}

@app.delete("/pages/{page_id}")
async def delete_page_ep(page_id: str, ok: bool = Depends(require_admin)):
    page_delete(page_id)
    log_event("page_deleted", page_id)
    return {"status": "deleted"}

# ── /projects ──────────────────────────────────────────────────────────────────
@app.get("/projects")
async def list_projects_ep(
    _admin: dict = Depends(require_admin_user),
):
    try:
        sites = [
            {"name": d, "path": f"/var/www/{d}",
             "active": f"/var/www/{d}" == WORKSPACE}
            for d in os.listdir("/var/www")
            if os.path.isdir(f"/var/www/{d}") and not d.startswith(".")
        ]
        return {"projects": sites or [{"name": "agentic-website",
                                       "path": WORKSPACE, "active": True}]}
    except Exception:
        return {"projects": [{"name": "agentic-website",
                               "path": WORKSPACE, "active": True}]}

# ── /gitlab ────────────────────────────────────────────────────────────────────
@app.get("/gitlab/projects")
async def gitlab_projects_ep(
    _admin: dict = Depends(require_admin_user),
):
    from brain_tools import gitlab_list_projects
    return {"result": gitlab_list_projects.invoke({})}

@app.post("/gitlab/clone")
async def gitlab_clone_ep(
    body: dict,
    _admin: dict = Depends(require_admin_user),
):
    from brain_tools import gitlab_clone
    pp = body.get("project_path", "")
    if not pp:
        raise HTTPException(status_code=400, detail="project_path required")
    return {"result": gitlab_clone.invoke({"project_path": pp,
                                           "target_subdir": body.get("target_subdir", "")})}

# ── /tools ─────────────────────────────────────────────────────────────────────
@app.get("/tools")
async def list_tools_ep(
    role: str = "all",
    _user: dict = Depends(require_authenticated_user),
):
    status = skills_status()
    tools = get_tools(role)
    return {
        "total": status["total"],
        "loaded": status["loaded"],
        "by_role": status["by_role"],
        "tools": [{"name": t.name,
                   "description": (t.description or "").split("\n")[0][:100]}
                  for t in tools],
    }

# ── /tools/shell/run, /tools/file/write, /tools/file/read, /tools/file/list ──
# These REST endpoints allow agent_skills_p1.py to call via _zc() using
# ZEROCLAW_URL pointing at the brain (port 8888) or via env override.
@app.post("/tools/shell/run")
async def tools_shell_run(
    body: dict,
    _actor: dict = Depends(require_execution_admin),
):
    """Execute a shell command in the workspace. Body: {command: str}"""
    from brain_tools import shell_run
    from brain_tools import workspace_scope
    cmd = body.get("command", "")
    if not cmd:
        raise HTTPException(400, "Missing 'command'")
    try:
        with workspace_scope(_internal_workspace(body, _actor)):
            result = shell_run.invoke({"command": cmd})
    except Exception as e:
        return {"output": str(e), "ok": False}
    failed = isinstance(result, str) and result.startswith("error:")
    return {"output": result, "ok": not failed}

@app.post("/tools/file/write")
async def tools_file_write(
    body: dict,
    _actor: dict = Depends(require_execution_admin),
):
    """Write a file in the workspace. Body: {path: str, content: str}"""
    from brain_tools import file_write, workspace_scope
    path = body.get("path", "")
    content = body.get("content", "")
    if not path:
        raise HTTPException(400, "Missing 'path'")
    try:
        with workspace_scope(_internal_workspace(body, _actor)):
            result = file_write.invoke({"path": path, "content": content})
    except Exception as e:
        return {"message": str(e), "ok": False}
    failed = isinstance(result, str) and result.startswith("error:")
    return {"message": result, "ok": not failed}

@app.post("/tools/file/read")
async def tools_file_read(
    body: dict,
    _actor: dict = Depends(require_execution_admin),
):
    """Read a file from the workspace. Body: {path: str}"""
    from brain_tools import file_read, workspace_scope
    path = body.get("path", "")
    if not path:
        raise HTTPException(400, "Missing 'path'")
    try:
        with workspace_scope(_internal_workspace(body, _actor)):
            result = file_read.invoke({"path": path})
    except Exception as e:
        return {"content": str(e), "ok": False}
    failed = isinstance(result, str) and result.startswith("error:")
    return {"content": result, "ok": not failed}

@app.post("/tools/file/list")
async def tools_file_list(
    body: dict,
    _actor: dict = Depends(require_execution_admin),
):
    """List files in workspace. Body: {path: str, recursive: bool, depth: int}"""
    import os
    from brain_tools import _safe_path, get_active_workspace, workspace_scope
    rel = body.get("path", "")
    try:
        depth = int(body.get("depth", 3))
    except (ValueError, TypeError):
        depth = 3
    try:
        with workspace_scope(_internal_workspace(body, _actor)):
            base = _safe_path(rel) if rel else get_active_workspace()
            skip = {".git", "node_modules", ".next", "__pycache__", ".turbo", "dist", "build"}
            lines = []
            for root, dirs, files in os.walk(base):
                dirs[:] = sorted(d for d in dirs if d not in skip)
                lv = root.replace(base, "").count(os.sep)
                if lv >= depth:
                    dirs.clear()
                    continue
                indent = "  " * lv
                lines.append(f"{indent}{os.path.basename(root) or '.'}/")
                for f in sorted(files):
                    sz = os.path.getsize(os.path.join(root, f)) // 1024
                    lines.append(f"{indent}  {f} ({sz}KB)")
    except ValueError as ve:
        return {"tree": f"error: {ve}", "ok": False}
    return {"tree": "\n".join(lines[:300]), "ok": True}


# ── /api/files — Phase A1 Codex/Claude-Code parity: read-only files mini-tree ──
# Spec: docs/audit-2026-05-24/wave2-handoffs/14-CODEX-CLAUDE-CODE-PARITY-PLAN.md §13.7
# READ-ONLY, path-allowlisted, no `..` traversal.
_FILES_ALLOW_ROOTS = (
    "/var/www/agentic-website",
    "/opt/agent-brain",
)
_FILES_MAX_BYTES = 256 * 1024   # 256 KB per file preview
_FILES_MAX_ITEMS = 800          # tree node cap
_FILES_SKIP = {".git", "node_modules", ".next", "__pycache__", ".turbo", "dist", "build", ".venv", "venv"}


def _files_resolve(root: str, sub: str = "") -> str:
    """Resolve a request path against the allowlist. Raises ValueError on rejection."""
    import os as _os
    if not root:
        raise ValueError("missing path")
    root_norm = _os.path.normpath(root)
    if root_norm not in _FILES_ALLOW_ROOTS:
        raise ValueError("root not allowlisted")
    if not _os.path.isdir(root_norm):
        raise ValueError("root does not exist")
    if not sub:
        return root_norm
    if ".." in sub.replace("\\", "/").split("/"):
        raise ValueError("traversal not allowed")
    if sub.startswith("/"):
        raise ValueError("relative path required")
    full = _os.path.normpath(_os.path.join(root_norm, sub))
    # Ensure resolved path still inside root
    if not (full == root_norm or full.startswith(root_norm + _os.sep)):
        raise ValueError("path escapes root")
    return full


@app.get("/files")
async def api_files(
    path: str = "",
    depth: int = 3,
    file: str = "",
    _actor: dict = Depends(require_execution_admin),
):
    """Read-only files endpoint (Codex/Claude-Code parity Phase A1).

    Two modes:
      - List tree: GET /files?path=<allowlisted-root>&depth=N
      - Read file: GET /files?path=<allowlisted-root>&file=<relative-path>

    Exposed publicly through nginx at /api/files (nginx strips /api/ prefix).

    Allowed roots: /var/www/agentic-website, /opt/agent-brain.
    No `..` traversal. Files limited to 256 KB preview.
    """
    import os as _os
    try:
        root = _files_resolve(path)
    except ValueError as ve:
        return {"ok": False, "error": str(ve)}
    # File read mode
    if file:
        try:
            target = _files_resolve(path, file)
        except ValueError as ve:
            return {"ok": False, "error": str(ve)}
        if not _os.path.isfile(target):
            return {"ok": False, "error": "not a file"}
        try:
            size = _os.path.getsize(target)
            with open(target, "rb") as fh:
                data = fh.read(_FILES_MAX_BYTES + 1)
            truncated = len(data) > _FILES_MAX_BYTES
            if truncated:
                data = data[:_FILES_MAX_BYTES]
            # Best-effort text decode; binaries get a placeholder
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                try:
                    text = data.decode("latin-1")
                except Exception:
                    text = "(binary file — not previewable)"
            return {
                "ok": True,
                "path": _os.path.relpath(target, root).replace("\\", "/"),
                "root": root,
                "size": size,
                "truncated": truncated,
                "content": text,
            }
        except (OSError, IOError) as ee:
            return {"ok": False, "error": f"read failed: {ee.__class__.__name__}"}
    # Tree mode
    try:
        depth = max(1, min(6, int(depth)))
    except (TypeError, ValueError):
        depth = 3
    items: list = []
    base_depth = root.count(_os.sep)
    try:
        for cur, dirs, files in _os.walk(root):
            d = cur.count(_os.sep) - base_depth
            if d >= depth:
                dirs[:] = []
            dirs[:] = sorted(x for x in dirs if x not in _FILES_SKIP and not x.startswith("."))
            files = sorted(x for x in files if not x.startswith("."))
            # Skip the root entry itself; emit child dirs + files
            if cur != root:
                items.append({
                    "type": "dir",
                    "name": _os.path.basename(cur),
                    "rel": _os.path.relpath(cur, root).replace("\\", "/"),
                    "depth": d - 1,
                })
            for fn in files:
                p = _os.path.join(cur, fn)
                try:
                    sz = _os.path.getsize(p)
                except OSError:
                    sz = 0
                items.append({
                    "type": "file",
                    "name": fn,
                    "rel": _os.path.relpath(p, root).replace("\\", "/"),
                    "size": sz,
                    "depth": d,
                })
                if len(items) >= _FILES_MAX_ITEMS:
                    break
            if len(items) >= _FILES_MAX_ITEMS:
                break
    except OSError as oe:
        return {"ok": False, "error": f"walk failed: {oe.__class__.__name__}"}
    return {
        "ok": True,
        "root": root,
        "depth": depth,
        "truncated": len(items) >= _FILES_MAX_ITEMS,
        "items": items,
    }


@app.post("/tools/http/get")
async def tools_http_get(
    body: dict,
    _actor: dict = Depends(require_execution_admin),
):
    """Fetch a URL via GET. Body: {url: str}. Returns {body: str, status: int, ok: bool}"""
    import urllib.request, urllib.error
    url = body.get("url", "")
    if not url:
        raise HTTPException(400, "Missing 'url'")
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            text = r.read().decode("utf-8", errors="replace")[:8000]
            return {"body": text, "status": r.status, "ok": True}
    except urllib.error.HTTPError as e:
        return {"body": str(e), "status": e.code, "ok": False}
    except Exception as e:
        return {"body": str(e), "status": 0, "ok": False}

@app.post("/tools/http/post")
async def tools_http_post(
    body: dict,
    _actor: dict = Depends(require_execution_admin),
):
    """POST JSON to a URL. Body: {url: str, body: any, content_type: str}. Returns {body: str, status: int, ok: bool}"""
    import urllib.request, urllib.error
    url = body.get("url", "")
    if not url:
        raise HTTPException(400, "Missing 'url'")
    payload = body.get("body", {})
    content_type = body.get("content_type", "application/json")
    try:
        data = json.dumps(payload).encode() if isinstance(payload, (dict, list)) else str(payload).encode()
        req = urllib.request.Request(url, data=data, headers={"Content-Type": content_type}, method="POST")
        with urllib.request.urlopen(req, timeout=15) as r:
            text = r.read().decode("utf-8", errors="replace")[:8000]
            return {"body": text, "status": r.status, "ok": True}
    except urllib.error.HTTPError as e:
        return {"body": str(e), "status": e.code, "ok": False}
    except Exception as e:
        return {"body": str(e), "status": 0, "ok": False}

# ── /tts — Voice Synthesis & Cloning API ─────────────────────────────────────
# DaveAI voice output is intentionally Azure English Neural only.  Legacy
# endpoint names remain for internal compatibility, but they no longer expose
# local/robot/non-Azure backends.
@app.post("/tts/synthesize")
async def tts_synthesize_ep(
    body: dict,
    user: dict = Depends(require_authenticated_user),
):
    """Compatibility wrapper for Azure-only speech synthesis."""
    text = body.get("text") or body.get("prompt") or ""
    voice = body.get("voice") or body.get("voice_id") or "en-GB-MaisieNeural"
    return await azure_tts_ep(
        {"text": text, "voice": voice, "rate": body.get("speed", body.get("rate", 1.0))},
        user,
    )

@app.post("/tts/clone")
async def tts_clone_ep(
    body: dict,
    _user: dict = Depends(require_authenticated_user),
):
    """Voice cloning is disabled for DaveAI's Azure-only voice policy."""
    raise HTTPException(
        410,
        "Voice cloning is retired. DaveAI voice output is restricted to approved English Azure Neural voices.",
    )

@app.get("/tts/voices")
async def tts_voices_ep(backend: str = ""):
    """Compatibility voice list: approved English Azure Neural voices only."""
    return await azure_voices_ep()

@app.get("/tts/backends")
async def tts_backends_ep():
    """Compatibility backend status: Azure is the only DaveAI voice backend."""
    return {
        "backends": {
            "azure": {
                "enabled": True,
                "provider": "azure",
                "default": "en-GB-MaisieNeural",
                "voice_count": len(AZURE_ENGLISH_VOICES),
            }
        },
        "ts": datetime.now().isoformat(),
    }


@app.post("/api/azure-tts")
@app.post("/azure-tts")
async def azure_tts_ep(
    body: dict,
    _user: dict = Depends(require_authenticated_user),
):
    """Server-side Azure Speech synthesis. DaveAI only permits English Azure voices."""
    import asyncio
    import urllib.error
    import urllib.request

    text = str(body.get("text", "")).strip()
    voice = str(body.get("voice") or "en-GB-MaisieNeural").strip()
    if not text:
        raise HTTPException(400, "Missing 'text'")
    if not voice.startswith("en-") or voice not in AZURE_ENGLISH_VOICES:
        raise HTTPException(400, "DaveAI voice output is restricted to approved Azure English voices")

    key, region = _azure_speech_config()
    safe_text = _natural_ssml_text(text, 2000)
    safe_voice = _ssml_escape(voice)
    rate = body.get("rate", 1.0)
    rate_float = _natural_tts_rate(rate)
    ssml = (
        '<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" '
        'xmlns:mstts="https://www.w3.org/2001/mstts" xml:lang="en-US">'
        f'<voice name="{safe_voice}"><prosody rate="{rate_float:.2f}">{safe_text}</prosody></voice></speak>'
    ).encode("utf-8")
    output_format = "audio-24khz-48kbitrate-mono-mp3"
    endpoint = f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1"

    def _call_azure() -> bytes:
        req = urllib.request.Request(
            endpoint,
            data=ssml,
            method="POST",
            headers={
                "Ocp-Apim-Subscription-Key": key,
                "Content-Type": "application/ssml+xml",
                "X-Microsoft-OutputFormat": output_format,
                "User-Agent": "DaveAI-Azure",
            },
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.read()

    try:
        loop = asyncio.get_event_loop()
        audio = await loop.run_in_executor(None, _call_azure)
    except urllib.error.HTTPError as e:
        log_event("azure_tts_error", f"status={e.code} voice={voice}")
        raise HTTPException(502, f"Azure Speech returned {e.code}")
    except Exception as e:
        log_event("azure_tts_error", f"{type(e).__name__} voice={voice}")
        raise HTTPException(502, "Azure Speech synthesis failed")

    if len(audio) < 100:
        raise HTTPException(502, "Azure Speech returned empty audio")
    return Response(
        content=audio,
        media_type="audio/mpeg",
        headers={
            "Cache-Control": "no-store",
            "X-DaveAI-Voice-Provider": "azure",
            "X-DaveAI-Voice-Pacing": "natural",
            "X-DaveAI-Voice-Rate": f"{rate_float:.2f}",
        },
    )

@app.post("/tts/dispatch")
async def tts_dispatch_ep(
    body: dict,
    user: dict = Depends(require_authenticated_user),
):
    """Compatibility dispatcher: Azure-only synthesis."""
    prompt = body.get("prompt") or body.get("text") or ""
    if not prompt:
        raise HTTPException(400, "Missing 'prompt'")
    voice = body.get("voice") or body.get("voice_id") or "en-GB-MaisieNeural"
    log_event("tts_dispatch_azure", prompt[:80])
    return await azure_tts_ep(
        {"text": prompt, "voice": voice, "rate": body.get("rate", 1.0)},
        user,
    )

# ── /memory ────────────────────────────────────────────────────────────────────
@app.get("/memory/{agent}")
async def get_memory_ep(agent: str, q: str = "", ok: bool = Depends(require_admin)):
    if q:
        return {"results": mem_search(agent, q)}
    return {"value": mem_get(agent, "workspace_tree")}

@app.post("/memory/{agent}")
async def set_memory_ep(agent: str, body: dict, ok: bool = Depends(require_admin)):
    mem_set(agent, body.get("key", "note"), body.get("value", ""))
    return {"status": "ok"}

# ── /events (global SSE monitor) ──────────────────────────────────────────────
@app.get("/events")
async def events_monitor(
    _admin: dict = Depends(require_admin_user),
):
    listener = bus_subscribe()

    def _stream():
        try:
            # replay last 20 buffered events
            for ev in _event_bus[-20:]:
                yield sse(ev)
            while True:
                try:
                    item = listener.get(timeout=60)
                    yield sse(item)
                except Exception:
                    yield sse({"type": "ping"})
        finally:
            bus_unsubscribe(listener)

    return StreamingResponse(_stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache",
                                      "X-Accel-Buffering": "no"})

# ── /log /rollback ─────────────────────────────────────────────────────────────
def _structured_git_log(n: int = 20) -> list:
    """Parse git log into [{hash, message, author, date}] list."""
    import subprocess
    fmt = "%H\x1f%s\x1f%an\x1f%aI"   # hash, subject, author, ISO date
    r = subprocess.run(
        f"git log --format='{fmt}' -{n}",
        shell=True, capture_output=True, text=True, cwd=WORKSPACE)
    commits = []
    for line in r.stdout.strip().splitlines():
        parts = line.split("\x1f")
        if len(parts) == 4:
            commits.append({"hash": parts[0], "message": parts[1],
                            "author": parts[2], "date": parts[3]})
    return commits

@app.get("/log")
async def log_ep(
    n: int = 20,
    _user: dict = Depends(require_authenticated_user),
):
    return {"log": _structured_git_log(n), "builds": recent_builds(5)}

@app.post("/rollback")
async def rollback_ep(body: dict, ok: bool = Depends(require_admin)):
    ref = body.get("ref", "HEAD~1")
    git_rollback(ref)
    return {"status": "ok", "rolled_back_to": ref}

@app.get("/health")
async def health():
    sk = skills_status()
    return {
        "status": "ok", "version": "4.0.0",
        "workspace": WORKSPACE,
        "public_dir": PUBLIC_DIR,
        "tools": sk["total"], "skills_loaded": sk["loaded"],
        "agents": list(_agent_status.keys()),
        "ts": datetime.now().isoformat(),
    }

@app.get("/status")
async def status_ep(
    _user: dict = Depends(require_authenticated_user),
):
    return {
        "version": "4.0.0", "workspace": WORKSPACE,
        "log": git_log(5), "agents": _agent_status,
        "builds": recent_builds(3),
    }

@app.get("/watchdog")
async def watchdog_ep(ok: bool = Depends(require_admin)):
    return full_status()

@app.get("/analytics")
async def analytics_ep(ok: bool = Depends(require_admin)):
    db = get_db()
    rows = db.execute(
        "SELECT * FROM analytics ORDER BY ts DESC LIMIT 100").fetchall()
    db.close()
    return {"events": [dict(r) for r in rows]}

# ── WebSocket ────────────────────────────────────────────────────────────────
@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    import asyncio
    token = ws.query_params.get("token", "")
    ws_user = get_user_from_token(token) if token else None
    if not ws_user:
        await ws.close(code=4401)
        return
    await ws.accept()
    log_event("ws_connect", ws.client.host if ws.client else "")
    pq = new_req_queue("ws")
    while True:
        try:
            data = await ws.receive_json()
            msg = data.get("message", "")
            requested_agent = str(data.get("agent") or "auto").lower()
            if requested_agent not in _VALID_REQUESTED_AGENTS:
                await ws.send_json({"type": "error", "msg": "Unknown agent selection"})
                continue
            if is_website_change(msg):
                await ws.send_json({
                    "type": "error",
                    "msg": "Project builds require the authenticated /stream endpoint.",
                })
                continue

            def _bg():
                quick_reply(msg, pq, requested_agent=requested_agent)
                pq.put(None)

            threading.Thread(target=_bg, daemon=True).start()
            while True:
                try:
                    item = pq.get(timeout=0.08)
                    if item is None: break
                    await ws.send_json(item)
                except queue.Empty:
                    await asyncio.sleep(0.04)
        except Exception as e:
            try: await ws.send_json({"type": "error", "msg": str(e)})
            except Exception: break
    close_req_queue("ws")

# ── Startup event ───────────────────────────────────────────────────────────────
# ── /checkpoint ────────────────────────────────────────────────────────────────
@app.get("/checkpoint/status")
async def checkpoint_status_ep(site: str = "main", ok: bool = Depends(require_admin)):
    """Get the most recent active checkpoint for a site."""
    from brain_checkpoint import checkpoint_latest_for_site, checkpoint_list
    latest = checkpoint_latest_for_site(site)
    recent = checkpoint_list(site, limit=5)
    return {
        "latest": latest,
        "recent": recent,
        "site": site,
        "ts": datetime.now().isoformat(),
    }

@app.post("/checkpoint/expire")
async def checkpoint_expire_ep(ok: bool = Depends(require_admin)):
    """Delete checkpoints older than TTL (24h). Returns count deleted."""
    from brain_checkpoint import checkpoint_expire
    n = checkpoint_expire()
    log_event("checkpoint_expire", f"deleted {n} old checkpoints")
    return {"status": "ok", "deleted": n}

# ── /budget/status ──────────────────────────────────────────────────────────────
@app.get("/budget/status")
async def budget_status_ep(
    _admin: dict = Depends(require_admin_user),
):
    """Get current circuit breaker limits and budget config."""
    try:
        from brain_graph import _CB
        return {"limits": _CB, "ts": datetime.now().isoformat()}
    except ImportError:
        return {"limits": {}, "error": "brain_graph not loaded", "ts": datetime.now().isoformat()}

# ── /qa/report ──────────────────────────────────────────────────────────────────
@app.post("/qa/report")
async def qa_report_ep(
    body: dict,
    _admin: dict = Depends(require_admin_user),
):
    """
    Run visual QA on a URL and return a report.
    Body: {url: str, site_name: str}
    """
    import asyncio
    url       = body.get("url", "http://localhost:3001")
    site_name = body.get("site_name", "main")
    log_event("qa_report", url)
    try:
        from brain_visual_qa import visual_qa_loop
        loop = asyncio.get_event_loop()
        result = await asyncio.wait_for(
            loop.run_in_executor(None, visual_qa_loop, url, site_name),
            timeout=300,
        )
        return result
    except asyncio.TimeoutError:
        return {"error": "QA timed out (5 min limit)", "passed": False}
    except ImportError:
        return {"error": "brain_visual_qa not available", "passed": False}
    except Exception as e:
        return {"error": str(e), "passed": False}

# ── /openhands/status ───────────────────────────────────────────────────────────
@app.get("/openhands/status")
async def openhands_status_ep(
    _user: dict = Depends(require_authenticated_user),
):
    """Check if OpenHands Docker agent is available."""
    try:
        from brain_openhands import openhands_health
        return openhands_health()
    except ImportError:
        return {"ok": False, "msg": "brain_openhands not available"}

# ── /deploy ─────────────────────────────────────────────────────────────────────
@app.post("/deploy/staging")
async def deploy_staging_ep(ok: bool = Depends(require_admin)):
    """Deploy to staging environment (port 3002). Runs build + PM2 reload."""
    import asyncio
    log_event("deploy_staging", "started")
    try:
        from brain_deploy import deploy_staging
        loop = asyncio.get_event_loop()
        result = await asyncio.wait_for(
            loop.run_in_executor(None, deploy_staging),
            timeout=360,
        )
        log_event("deploy_staging", "done" if result.get("ok") else "failed")
        return result
    except asyncio.TimeoutError:
        return {"ok": False, "message": "Deploy timed out (6 min limit)"}
    except ImportError:
        return {"ok": False, "message": "brain_deploy not available"}

@app.post("/deploy/production")
async def deploy_production_ep(ok: bool = Depends(require_admin)):
    """Full blue/green deploy: staging → health check → production swap. Triple failsafe."""
    import asyncio
    log_event("deploy_production", "started")
    try:
        from brain_deploy import full_deploy
        loop = asyncio.get_event_loop()
        result = await asyncio.wait_for(
            loop.run_in_executor(None, full_deploy),
            timeout=600,
        )
        log_event("deploy_production", "done" if result.get("ok") else "failed")
        return result
    except asyncio.TimeoutError:
        return {"ok": False, "stage": "timeout", "message": "Deploy timed out (10 min limit)"}
    except ImportError:
        return {"ok": False, "message": "brain_deploy not available"}

@app.post("/deploy/rollback")
async def deploy_rollback_ep(ok: bool = Depends(require_admin)):
    """Emergency rollback to last-good-deploy git tag."""
    import asyncio
    log_event("deploy_rollback", "started")
    try:
        from brain_deploy import rollback_to_last_good
        loop = asyncio.get_event_loop()
        result = await asyncio.wait_for(
            loop.run_in_executor(None, rollback_to_last_good),
            timeout=120,
        )
        log_event("deploy_rollback", "done" if result.get("ok") else "failed")
        return result
    except asyncio.TimeoutError:
        return {"ok": False, "message": "Rollback timed out"}
    except ImportError:
        return {"ok": False, "message": "brain_deploy not available"}

# ── /discuss — Agent Inter-Communication ──────────────────────────────────────
@app.post("/discuss/start")
async def discuss_start_ep(
    body: dict,
    _admin: dict = Depends(require_admin_user),
):
    """Start a new agent discussion. Body: {topic: str, agents: [str], max_turns: int}"""
    from brain_discuss import discussion_create
    topic = body.get("topic", "")
    if not topic:
        raise HTTPException(400, "topic is required")
    agents = body.get("agents", ["alice", "charlotte", "george"])
    max_turns = int(body.get("max_turns", 16))
    disc = discussion_create(topic, agents, max_turns)
    log_event("discuss_start", f"{disc['id']}: {topic[:80]}")
    return disc

@app.get("/discuss/list")
async def discuss_list_ep(
    _admin: dict = Depends(require_admin_user),
):
    from brain_discuss import discussion_list
    return {"discussions": discussion_list()}

@app.get("/discuss/{disc_id}")
async def discuss_get_ep(
    disc_id: str,
    _admin: dict = Depends(require_admin_user),
):
    from brain_discuss import discussion_get
    disc = discussion_get(disc_id)
    if not disc:
        raise HTTPException(404, "Discussion not found")
    return disc

@app.post("/discuss/{disc_id}/run")
async def discuss_run_ep(
    disc_id: str,
    _admin: dict = Depends(require_admin_user),
):
    """Run the discussion loop, streaming turns via SSE."""
    import asyncio
    from brain_discuss import discussion_get, discussion_run
    disc = discussion_get(disc_id)
    if not disc:
        raise HTTPException(404, "Discussion not found")
    log_event("discuss_run", disc_id)

    turn_queue = queue.Queue()

    def _on_turn(turn):
        turn_queue.put(turn)

    def _run():
        try:
            discussion_run(disc_id, on_turn=_on_turn)
        except Exception as e:
            turn_queue.put({"error": str(e)})
        finally:
            turn_queue.put(None)

    threading.Thread(target=_run, daemon=True).start()

    def _events():
        yield f"data: {json.dumps({'type': 'discussion_started', 'discussionId': disc_id})}\n\n"
        while True:
            try:
                item = turn_queue.get(timeout=300)
                if item is None:
                    yield f"data: {json.dumps({'type': 'discussion_completed', 'discussionId': disc_id})}\n\n"
                    break
                if "error" in item:
                    yield f"data: {json.dumps({'type': 'error', 'msg': item['error']})}\n\n"
                    break
                yield f"data: {json.dumps({'type': 'turn_added', 'discussionId': disc_id, 'turn': item})}\n\n"
            except Exception:
                yield f"data: {json.dumps({'type': 'error', 'msg': 'timeout'})}\n\n"
                break

    return StreamingResponse(_events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache",
                                      "X-Accel-Buffering": "no"})

@app.post("/discuss/{disc_id}/inject")
async def discuss_inject_ep(disc_id: str, body: dict):
    """Inject a user message into a running discussion."""
    from brain_discuss import discussion_inject
    content = body.get("content", "")
    if not content:
        raise HTTPException(400, "content is required")
    turn = discussion_inject(disc_id, content)
    if not turn:
        raise HTTPException(404, "Discussion not found")
    return turn

@app.on_event("startup")
async def on_startup():
    # Initialize multi-user auth tables
    try:
        init_users_table()
        log_event("users_init", "users table ready")
    except Exception as _e:
        log_event("users_init_warn", str(_e))
    # Initialize /db/* API tables
    try:
        init_db_api_tables()
        log_event("db_api_init", "db api tables ready")
    except Exception as _e:
        log_event("db_api_init_warn", str(_e))
    start_monitor(interval_s=60)
    # Wire self-improvement scheduler as a background daemon thread
    # Self-improve thread DISABLED — it competes with coder agent for LLM/GPU.
    # Run self-improve as a separate PM2 process with lower priority instead.
    log_event("self_improve", "startup thread disabled — use PM2 process if needed")
    # Register core brain_tools in skill registry (late binding avoids circular import)
    try:
        from brain_tools import file_write, file_read, shell_run, git_status_tool
        from brain_skills import TOOLS_BY_NAME, ALL_SKILLS
        for _t in [file_write, file_read, shell_run, git_status_tool]:
            if _t.name not in TOOLS_BY_NAME:
                TOOLS_BY_NAME[_t.name] = _t
                ALL_SKILLS.append(_t)
        log_event("tools", f"registered core tools: {[t.name for t in [file_write, file_read, shell_run, git_status_tool]]}")
    except Exception as _e:
        log_event("tools_warn", f"could not register core tools: {_e}")
    log_event("brain_start", "v4 started")
