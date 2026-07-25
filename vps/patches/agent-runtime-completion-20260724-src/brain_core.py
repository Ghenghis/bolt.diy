"""brain_core.py — config, constants, shared state. Base layer; zero internal imports."""
import hashlib
import os
from dotenv import load_dotenv

load_dotenv()

# ── LLM / services ────────────────────────────────────────────────────────────
WORKSPACE     = os.getenv("WORKSPACE",     "/var/www/agentic-website")
LLM_BASE      = os.getenv("LITELLM_URL",   "http://127.0.0.1:4000")
HEAVY         = os.getenv("HEAVY_MODEL",   "heavy-coder")
FAST          = os.getenv("FAST_MODEL",    "fast-agent")
VISION        = os.getenv("VISION_MODEL",  "vision")
AUTO          = os.getenv("AUTONOMY",      "supervised")
ZC_URL        = os.getenv("ZEROCLAW_URL",  "http://127.0.0.1:3000")
ANTHROPIC_KEY = os.getenv("ANTHROPIC_API_KEY", "")

# ── Multi-pipeline endpoints ──────────────────────────────────────────────────
COMFYUI_URL    = os.getenv("COMFYUI_URL",     "http://localhost:8188")
TTS_URL        = os.getenv("TTS_URL",         "http://localhost:5050")
EMBED_URL      = os.getenv("EMBED_URL",       "http://localhost:1234")
# TTS backends (see MODEL_DB_PART6_VOICE_TOOLS.md for full inventory)
ALLTALK_URL    = os.getenv("ALLTALK_URL",     "http://localhost:7851")
CHATTERBOX_URL = os.getenv("CHATTERBOX_URL",  "http://localhost:8003")
FISHSPEECH_URL = os.getenv("FISHSPEECH_URL",  "http://localhost:8080")
GPTSOVITS_URL  = os.getenv("GPTSOVITS_URL",   "http://localhost:9880")
KOBOLDCPP_URL  = os.getenv("KOBOLDCPP_URL",   "http://localhost:5001")

# ── External services ──────────────────────────────────────────────────────────
GITLAB_URL  = os.getenv("GITLAB_URL",   "http://localhost:8929")
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL",  "fnice1971@gmail.com")
SMTP_HOST   = os.getenv("SMTP_HOST",    "smtp.gmail.com")
SMTP_PORT   = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER   = os.getenv("SMTP_USER",    "")
SMTP_PASS   = os.getenv("SMTP_PASS",    "")

# ── Security ───────────────────────────────────────────────────────────────────
JWT_SECRET  = os.getenv("JWT_SECRET", "daveai-jwt-secret-change-me")
INTERNAL_EXEC_TOKEN = os.getenv("DAVEAI_INTERNAL_TOKEN") or hashlib.sha256(
    f"{JWT_SECRET}:daveai-internal-exec-v1".encode("utf-8")
).hexdigest()
_JWT_WEAK_VALUES = {
    "daveai-jwt-secret-change-me",
    "daveai-jwt-change-me-in-prod",
}
if len(JWT_SECRET) < 32 or JWT_SECRET in _JWT_WEAK_VALUES:
    import warnings
    warnings.warn(
        "SECURITY: JWT_SECRET is weak or uses a known placeholder. "
        "Set a strong random JWT_SECRET env var in ecosystem.config.js immediately.",
        RuntimeWarning,
        stacklevel=2,
    )

# ── Filesystem paths ───────────────────────────────────────────────────────────
DB_PATH    = "/opt/agent-brain/daveai.db"
VAULT_PATH = "/opt/agent-brain/keyvault.json"
SHOTS_DIR  = "/opt/agent-brain/screenshots"
LOG_DIR    = "/opt/agent-brain/logs"
PUBLIC_DIR = os.getenv("PUBLIC_DIR", "/var/www/agentic-website/public")

# ── Agent roles ────────────────────────────────────────────────────────────────
AGENT_ROLES = ["supervisor", "coder", "asset", "qa"]

# ── Shared mutable state (mutated by brain_events) ────────────────────────────
_agent_status: dict = {
    role: {"status": "idle", "task": "", "progress": 0, "model": "", "ts": ""}
    for role in AGENT_ROLES
}
_pqueues: dict   = {}   # req_id → queue.Queue for SSE
_event_bus: list = []   # rolling event buffer for /events monitor

# ── Runtime model overrides ────────────────────────────────────────────────────
# Maps role → model string override set via POST /agents/{role}/model.
# brain_graph reads this when constructing new LLM instances.
_agent_models: dict = {}  # e.g. {"coder": "openrouter/openai/gpt-4o-mini"}

# ── Routing ────────────────────────────────────────────────────────────────────
# Wave-2 narrowing (2026-05-25): the previous flat substring match on bare verbs
# like "build", "add", "make" caused false positives. e.g. "build nothing, just
# answer hi" was routed through the full LangGraph supervisor->coder ReAct
# pipeline, and the agent's THOUGHT:/FINAL: control tokens leaked into the chat
# bubble (see docs/audit-2026-05-24/playwright-proof/.../REPAIR-TICKET-prompt-4.md).
#
# New rules:
#   1) Hard "no-build" overrides — short-circuit to chat path even if a build
#      verb appears later in the sentence.
#   2) Multi-word build phrases — ambiguous verbs require a determiner / object
#      pronoun ("build a", "build me", "make the", etc.) to qualify.
#   3) Unambiguous keywords still single-word match (e.g. "refactor", "deploy",
#      "tailwind"); these almost never appear in casual conversation.
import re as _re

# Phrases that EXPLICITLY tell the brain not to build, even if a build verb
# appears later in the same message. Checked first; if any match → chat path.
NO_BUILD_OVERRIDES = [
    "build nothing", "do not build", "don't build", "dont build",
    "just answer", "just reply", "just say",
    "answer with", "answer in", "reply with", "reply in",
    "respond with", "respond in",
    "no build", "without building", "skip the build",
]

# Single-word keywords that are unambiguous build / change verbs. These rarely
# appear in casual chat, so a bare substring hit is sufficient.
UNAMBIGUOUS_KEYWORDS = [
    "refactor", "rebuild", "rewrite", "implement", "deploy", "redeploy",
    "scaffold", "migrate", "configure", "reconfigure",
    "tailwind", "javascript", "typescript", "eslint",
    "navbar", "footer", "hero section", "dark mode",
    "responsive layout", "grid layout",
    "gradient background",
]

# Multi-word phrase regexes for ambiguous verbs ("build", "make", "add", ...).
# Each requires a determiner / pronoun / object marker after the verb. This
# preserves real build triggers like "build me a landing page" while rejecting
# "build nothing" / "just say hi".
_BUILD_VERB_PHRASES = [
    r"\bbuild\s+(a|an|the|me|us|out|some|my)\b",
    r"\bcreate\s+(a|an|the|me|us|some|my)\b",
    r"\bmake\s+(a|an|the|me|us|it|some|my)\b",
    r"\badd\s+(a|an|the|some|my)\b",
    r"\bdesign\s+(a|an|the|me|us|some|my)\b",
    r"\bupdate\s+(a|an|the|my|this|that)\b",
    r"\bchange\s+(a|an|the|my|this|that|color|colour|font|layout|style)\b",
    r"\bmodify\s+(a|an|the|my|this|that)\b",
    r"\bremove\s+(a|an|the|my|this|that)\b",
    r"\bdelete\s+(a|an|the|my|this|that)\b",
    r"\bfix\s+(a|an|the|my|this|that|all|every)\b",
    r"\binstall\s+(a|an|the|some|my)\b",
    r"\bstyle\s+(the|a|my|this|that)\b",
    r"\bset\s+up\s+(a|an|the|my|some)\b",
    r"\bgenerate\s+(a|an|the|me|us|some|my)\b",
]
_BUILD_PHRASE_RE = _re.compile("|".join(_BUILD_VERB_PHRASES), _re.IGNORECASE)

# Object-noun patterns that are obviously website work even without a verb
# phrase. E.g. "a hero with a CTA" / "the navbar component".
OBJECT_PHRASES = [
    "landing page", "hero section", "nav bar", "navbar component",
    "footer section", "contact form", "signup form", "login form",
    "react component", "next.js page", "tailwind class",
    "dark mode toggle", "responsive nav",
]

VISUAL_QA_PHRASES = [
    "check mobile layout", "test mobile layout", "review mobile layout",
    "mobile viewport", "mobile preview", "responsive layout",
    "responsive check", "layout check", "visual check", "visual qa",
    "preview window", "action window",
]

GAME_BUILD_KEYWORDS = [
    "checkers", "draughts", "chess", "stockfish", "hangman",
    "wheel of fortune", "wheel of fortiune", "word puzzle",
]

GAME_BUILD_CONTEXT = [
    "game", "play", "player", "ai", "board", "piece", "pieces",
    "crowning", "crowned", "jumping", "jump", "capture",
    "legal move", "checkmate", "puzzle", "vowel", "spin",
]

DESTRUCTIVE_PHRASES = [
    "rebuild all", "delete everything", "wipe site", "start from scratch",
    "drop all", "reset everything",
]


def is_website_change(msg: str) -> bool:
    """Decide whether a user message should route to the build pipeline.

    Returns True only when the message clearly asks for a website / code
    change. Casual chat, greetings, and explicit "don't build" prompts return
    False so they take the lightweight chat path (quick_reply / Alice).
    """
    if not msg or len(msg) <= 8:
        return False
    low = msg.lower()

    # 1) Hard overrides — explicit "don't build" wins even if a verb appears.
    if any(p in low for p in NO_BUILD_OVERRIDES):
        return False

    # 2) Unambiguous single-word keywords.
    if any(k in low for k in UNAMBIGUOUS_KEYWORDS):
        return True

    # 3) Object-noun patterns that are obviously website work.
    if any(p in low for p in OBJECT_PHRASES):
        return True

    # 3b) Visual QA/read-only preview checks should use the agent tool path.
    if any(p in low for p in VISUAL_QA_PHRASES):
        return True

    # 3c) Game requests are often short and noun-heavy. Route those to the
    # agent path when the message names a game plus build/play context.
    if any(p in low for p in GAME_BUILD_KEYWORDS) and any(p in low for p in GAME_BUILD_CONTEXT):
        return True

    # 4) Multi-word build verb phrases (verb + determiner / pronoun).
    if _BUILD_PHRASE_RE.search(low):
        return True

    return False

def is_destructive(msg: str) -> bool:
    low = msg.lower()
    return AUTO == "supervised" and any(p in low for p in DESTRUCTIVE_PHRASES)
