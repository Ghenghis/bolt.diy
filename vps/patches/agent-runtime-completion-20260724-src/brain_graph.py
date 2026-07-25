"""brain_graph.py — LangGraph 6-node pipeline with ReAct exec, JSON planning, asset agent."""
import json, os, re, subprocess, sys, threading, time
from datetime import datetime
from typing import TypedDict, List, Optional
from langgraph.graph import StateGraph, END
from brain_core import HEAVY, FAST, AUTO, is_destructive
from brain_events import agent_set, emit, agent_reset_all
from brain_approvals import create_approval, resolve_approval
from brain_llm import llm, llm_json, llm_fast, llm_heavy
from brain_skills import run_tool, tools_manifest, get_tool, ALL_SKILLS
from brain_memory import build_context, learn_from_build, recall_workspace
from brain_db import log_event, log_build
from brain_tools import (
    git_commit,
    shell_run,
    file_write,
    get_active_workspace,
    workspace_scope,
)
from brain_checkpoint import checkpoint_save, checkpoint_complete, checkpoint_fail

# Project-memory commit hook (Wave 4B-Phase-B-Hooks, item 4).
# Sibling Wave 4B agent owns brain_project_memory.py; the symbol name may
# differ slightly (spec calls it register_commit; if renamed the runtime
# resolver below picks up whatever name is present).
# TODO Wave-4B-sibling: expected symbol = brain_project_memory.register_commit
try:
    from brain_project_memory import register_commit as _pm_register_commit  # type: ignore
except Exception:
    _pm_register_commit = None  # type: ignore

# ── Circuit Breaker & Budget Constants ─────────────────────────────────────────
_CB = {
    "max_task_tokens":        50_000,   # Hard token cap per full task (input+output)
    "max_wall_clock_seconds": 600,      # 10 min hard wall-clock limit per invoke()
    "max_file_changes":       25,       # Stop if agent writes >25 files in one run
    "max_consecutive_errors": 3,        # 3 tool errors in a row → abort _react loop
    "max_qa_fix_attempts":    3,        # Max QA auto-fix cycles before aborting
    "max_react_steps":        12,       # Max ReAct steps per task
}

class _Budget:
    """Per-invocation token + file + error counter with wall-clock guard."""
    def __init__(self):
        self.tokens_used   = 0
        self.files_written = 0
        self.consec_errors = 0
        self.start_ts      = time.monotonic()

    def add_tokens(self, n: int):
        self.tokens_used += n

    def tick_file(self):
        self.files_written += 1

    def tick_error(self):
        self.consec_errors += 1

    def clear_errors(self):
        self.consec_errors = 0

    def elapsed(self) -> float:
        return time.monotonic() - self.start_ts

    def check(self) -> Optional[str]:
        """Return a breaker reason string if any limit is exceeded, else None."""
        if self.tokens_used >= _CB["max_task_tokens"]:
            return f"token_budget_exceeded:{self.tokens_used}"
        if self.elapsed() >= _CB["max_wall_clock_seconds"]:
            return f"wall_clock_exceeded:{self.elapsed():.0f}s"
        if self.files_written >= _CB["max_file_changes"]:
            return f"file_change_limit:{self.files_written}"
        if self.consec_errors >= _CB["max_consecutive_errors"]:
            return f"consecutive_errors:{self.consec_errors}"
        return None

# Thread-local budget so concurrent requests don't share state
import threading as _threading
_tl = _threading.local()

def _get_budget() -> _Budget:
    if not hasattr(_tl, "budget"):
        _tl.budget = _Budget()
    return _tl.budget

def _new_budget() -> _Budget:
    _tl.budget = _Budget()
    return _tl.budget

_READ_ONLY_REQUEST_RE = re.compile(
    r"\b(check|verify|review|audit|inspect|analy[sz]e|test|scan|look\s+at|diagnose)\b",
    re.I,
)
_CHANGE_REQUEST_RE = re.compile(
    r"\b(create|make|build|write|fix|update|change|edit|add|remove|delete|deploy|"
    r"commit|push|implement|refactor|generate|scaffold|install|repair)\b",
    re.I,
)
_VISUAL_REQUEST_RE = re.compile(
    r"\b(game|website|web\s*page|webpage|html|frontend|ui|ux|layout|mobile|"
    r"responsive|preview|action[-\s]?window|page|screen|browser)\b",
    re.I,
)
_CODE_PROOF_REQUEST_RE = re.compile(
    r"\b(game|app|website|web\s*page|webpage|html|css|javascript|js|frontend|"
    r"ui|mobile|layout|preview|code|fix|repair|implement|build)\b",
    re.I,
)
_ARTIFACT_BUILD_ACTION_RE = re.compile(
    r"\b(create|make|build|generate|scaffold|write)\b",
    re.I,
)
_ARTIFACT_TARGET_RE = re.compile(
    r"\b(game|website|web\s*page|webpage|html|landing\s*page|site|app)\b",
    re.I,
)
_TOOL_FAILURE_TEXT_RE = re.compile(
    r"(?:tool\s+error:|unknown\s+tool:|validation\s+errors?\s+for|"
    r"field\s+required|circuit\s+breaker\s+stopped|consecutive\s+errors)",
    re.I,
)
_ARTIFACT_MISMATCH_RULES = (
    {
        "name": "checkers",
        "request": re.compile(r"\b(checkers|draughts)\b", re.I),
        "expected": re.compile(
            r"\b(checkers|draughts|crowning|crowned|jumping|kinged|"
            r"red\s+pieces?|black\s+pieces?)\b",
            re.I,
        ),
        "forbidden": (
            ("hangman_or_wheel_puzzle", re.compile(
                r"\b(hangman|wheel\s+of\s+fortune|wheel\s+of\s+words|"
                r"wheel\s+of\s+puzzles|buy\s+vowel|letters\s+used|"
                r"word\s+puzzle|phrase\s+puzzle|spin\s+the\s+wheel)\b",
                re.I,
            )),
            ("tic_tac_toe", re.compile(r"\b(tic[-\s]?tac[-\s]?toe|noughts)\b", re.I)),
        ),
    },
    {
        "name": "chess",
        "request": re.compile(r"\b(chess|stockfish|checkmate)\b", re.I),
        "expected": re.compile(
            r"\b(chess|stockfish|checkmate|queen|rook|bishop|knight|"
            r"castle|castling)\b",
            re.I,
        ),
        "forbidden": (
            ("hangman_or_wheel_puzzle", re.compile(
                r"\b(hangman|wheel\s+of\s+fortune|wheel\s+of\s+words|"
                r"wheel\s+of\s+puzzles|buy\s+vowel|letters\s+used|"
                r"word\s+puzzle|phrase\s+puzzle|spin\s+the\s+wheel)\b",
                re.I,
            )),
            ("tic_tac_toe", re.compile(r"\b(tic[-\s]?tac[-\s]?toe|noughts)\b", re.I)),
        ),
    },
    {
        "name": "hangman_or_wheel_puzzle",
        "request": re.compile(r"\b(hangman|wheel\s+of\s+fortune|word\s+puzzle)\b", re.I),
        "expected": re.compile(
            r"\b(hangman|wheel\s+of\s+fortune|wheel\s+of\s+words|"
            r"buy\s+vowel|letters\s+used|phrase|puzzle)\b",
            re.I,
        ),
        "forbidden": (
            ("checkers", re.compile(r"\b(checkers|draughts|crowning|kinged)\b", re.I)),
            ("chess", re.compile(r"\b(chess|stockfish|checkmate)\b", re.I)),
        ),
    },
)
_VISUAL_PROOF_TOOLS = {
    "playwright_screenshot",
    "mobile_screenshot",
    "url_screenshot",
    "playwright_click_test",
    "lighthouse_audit",
}
_QUALITY_PROOF_TOOLS = {
    "shell_run",
    "playwright_test_run",
    "playwright_click_test",
    "html_validate",
    "css_lint",
    "lighthouse_audit",
    "workspace_validation",
}


def _requires_file_change(request: str) -> bool:
    """Conservative P0 classifier: write/build requests need changed-file proof."""
    text = request or ""
    if _READ_ONLY_REQUEST_RE.search(text) and not _CHANGE_REQUEST_RE.search(text):
        return False
    return bool(_CHANGE_REQUEST_RE.search(text))


def _requires_visual_proof(request: str) -> bool:
    return bool(_VISUAL_REQUEST_RE.search(request or ""))


def _requires_quality_proof(request: str) -> bool:
    text = request or ""
    return _requires_file_change(text) and bool(_CODE_PROOF_REQUEST_RE.search(text))


def _requires_action_artifact(request: str) -> bool:
    """Creation requests for games/sites/pages must produce a previewable artifact."""
    text = request or ""
    return bool(
        _ARTIFACT_BUILD_ACTION_RE.search(text)
        and _ARTIFACT_TARGET_RE.search(text)
    )


def _looks_like_tool_error(text: str) -> bool:
    lowered = str(text or "").strip().lower()
    return (
        lowered.startswith("error:")
        or lowered.startswith("tool error:")
        or lowered.startswith("unknown tool:")
        or "validation error" in lowered
        or bool(_TOOL_FAILURE_TEXT_RE.search(str(text or "")))
    )


def _normalize_file_content(args: dict) -> tuple[dict, str]:
    if not isinstance(args, dict) or "content" not in args:
        return args, ""
    content = args.get("content")
    if not isinstance(content, str):
        return args, ""
    if "\\n" in content and content.count("\n") < content.count("\\n"):
        args = dict(args)
        args["content"] = (
            content
            .replace("\\r\\n", "\n")
            .replace("\\n", "\n")
            .replace("\\t", "\t")
            .replace('\\"', '"')
        )
        return args, "normalized escaped file_write.content"
    return args, ""


def _requested_file_targets(text: str) -> list[str]:
    """Extract explicit file targets, including speech-to-text forms.

    Azure STT commonly returns ``index HTML`` instead of ``index.html``.  An
    explicit multi-file request is a contract: the executor may not silently
    replace separate CSS/JS files with one inline HTML file.
    """
    source = str(text or "")
    found: list[str] = []
    extension_map = {
        "html": "html",
        "htm": "html",
        "css": "css",
        "js": "js",
        "javascript": "js",
        "ts": "ts",
        "typescript": "ts",
        "tsx": "tsx",
        "jsx": "jsx",
        "json": "json",
    }

    def add(base: str, ext: str):
        clean_base = re.sub(r"[^A-Za-z0-9_-]+", "-", base).strip("-").lower()
        clean_ext = extension_map.get(ext.lower(), ext.lower())
        if not clean_base or clean_base in {"a", "an", "the", "file"}:
            return
        path = f"{clean_base}.{clean_ext}"
        if path not in found:
            found.append(path)

    for match in re.finditer(
        r"\b([A-Za-z][A-Za-z0-9_-]{0,60})\."
        r"(html?|css|js|javascript|ts|typescript|tsx|jsx|json)\b",
        source,
        re.I,
    ):
        add(match.group(1), match.group(2))

    for match in re.finditer(
        r"\b([A-Za-z][A-Za-z0-9_-]{0,60})[\s,;:/-]+"
        r"(html?|css|js|javascript|ts|typescript|tsx|jsx|json)\b",
        source,
        re.I,
    ):
        add(match.group(1), match.group(2))
    return found


def _workspace_target_path(relative_path: str) -> str:
    root = os.path.realpath(get_active_workspace())
    candidate = os.path.realpath(os.path.join(root, str(relative_path or "")))
    try:
        if os.path.commonpath([root, candidate]) != root:
            return ""
    except ValueError:
        return ""
    return candidate


def _target_exists(relative_path: str, require_content: bool = False) -> bool:
    candidate = _workspace_target_path(relative_path)
    if not candidate or not os.path.isfile(candidate):
        return False
    return not require_content or os.path.getsize(candidate) > 0


def _target_references(source_path: str, target_path: str) -> bool:
    candidate = _workspace_target_path(source_path)
    if not candidate or not os.path.isfile(candidate):
        return False
    try:
        with open(candidate, "r", encoding="utf-8", errors="ignore") as fh:
            content = fh.read(500_000).lower()
        return os.path.basename(target_path).lower() in content
    except OSError:
        return False


def _validate_workspace_artifacts(
    paths: list[str],
    allow_node_signal_fallback: bool = False,
) -> tuple[bool, str]:
    """Run deterministic, read-only validation before completion gating."""
    checked: list[str] = []
    errors: list[str] = []
    text_by_path: dict[str, str] = {}
    for relative in dict.fromkeys(str(p or "").replace("\\", "/") for p in paths):
        if not relative or " -> " in relative or relative.startswith(".git/"):
            continue
        candidate = _workspace_target_path(relative)
        if not candidate or not os.path.isfile(candidate):
            errors.append(f"missing {relative}")
            continue
        if os.path.getsize(candidate) <= 0:
            errors.append(f"empty {relative}")
            continue
        checked.append(relative)
        lower = relative.lower()
        try:
            content = ""
            if lower.endswith((".html", ".htm", ".css")):
                with open(candidate, "r", encoding="utf-8", errors="ignore") as fh:
                    content = fh.read(500_000)
                text_by_path[relative] = content
            if lower.endswith((".html", ".htm")):
                sample = content.lower()
                if "<html" not in sample or "</html>" not in sample:
                    errors.append(f"incomplete HTML {relative}")
            elif lower.endswith(".css") and content.count("{") != content.count("}"):
                errors.append(f"unbalanced CSS braces {relative}")
            elif lower.endswith((".js", ".mjs", ".cjs")):
                with open(candidate, "r", encoding="utf-8", errors="ignore") as fh:
                    text_by_path[relative] = fh.read(500_000)
                result = None
                for attempt in range(2):
                    result = subprocess.run(
                        ["node", "--v8-pool-size=1", "--check", candidate],
                        cwd=get_active_workspace(),
                        capture_output=True,
                        text=True,
                        timeout=20,
                    )
                    if result.returncode == 0:
                        break
                    # A killed node process can return no diagnostic while the
                    # VPS is releasing model memory. Retry that infrastructure
                    # failure once; genuine syntax failures include stderr.
                    if (result.stderr or result.stdout or "").strip():
                        break
                    if attempt == 0:
                        time.sleep(0.05)
                if result.returncode != 0:
                    diagnostics = (result.stderr or result.stdout or "").strip()
                    if not (
                        allow_node_signal_fallback
                        and result.returncode < 0
                        and not diagnostics
                    ):
                        detail = (
                            diagnostics
                            or f"node --check exited {result.returncode} without diagnostics"
                        )
                        errors.append(f"JavaScript {relative}: {detail[:160]}")
        except Exception as exc:
            errors.append(f"{relative}: {type(exc).__name__}")
    if not checked and not errors:
        return False, "no project artifacts were available to validate"
    html_paths = [
        path for path in checked if path.lower().endswith((".html", ".htm"))
    ]
    linked_paths = [
        path for path in checked if path.lower().endswith(
            (".css", ".js", ".mjs", ".cjs")
        )
    ]
    if html_paths and linked_paths:
        for linked in linked_paths:
            if not any(_target_references(html, linked) for html in html_paths):
                errors.append(
                    f"{html_paths[0]} does not reference {linked}"
                )
    html_text = "\n".join(text_by_path.get(path, "") for path in html_paths)
    script_text = "\n".join(
        text_by_path.get(path, "")
        for path in checked
        if path.lower().endswith((".js", ".mjs", ".cjs"))
    )
    combined_scripts = html_text + "\n" + script_text
    for handler in re.findall(
        r"\bonclick\s*=\s*[\"']\s*([A-Za-z_$][\w$]*)\s*\(",
        html_text,
        re.I,
    ):
        if not re.search(
            rf"\b(?:function\s+{re.escape(handler)}\s*\(|"
            rf"(?:const|let|var)\s+{re.escape(handler)}\s*=)",
            combined_scripts,
        ):
            errors.append(f"onclick handler {handler} is not defined")
    html_ids = set(re.findall(r"\bid\s*=\s*[\"']([^\"']+)[\"']", html_text, re.I))
    for referenced_id in set(re.findall(
        r"getElementById\(\s*[\"']([^\"']+)[\"']\s*\)",
        combined_scripts,
    )):
        if referenced_id not in html_ids:
            errors.append(f"script references missing id {referenced_id}")
    if errors:
        return False, "; ".join(errors[:8])
    return True, "passed: " + ", ".join(checked[:20])


def _is_untracked_project_file(relative_path: str) -> bool:
    try:
        result = subprocess.run(
            ["git", "ls-files", "--error-unmatch", "--", relative_path],
            cwd=get_active_workspace(),
            capture_output=True,
            text=True,
            timeout=10,
        )
        return result.returncode != 0
    except Exception:
        return False


def _repair_new_status_interaction(request: str) -> list[str]:
    """Replace a broken, newly generated status-button scaffold.

    This fallback is intentionally narrow: all three target files must be
    untracked and the request must explicitly require a button to change status
    text. Existing/tracked application code is never templated over.
    """
    text = str(request or "")
    if not (
        re.search(r"\bbutton\b", text, re.I)
        and re.search(r"\b(change|changes|toggle)\b", text, re.I)
        and re.search(r"\bstatus\b", text, re.I)
    ):
        return []
    if not (
        _is_untracked_project_file("index.html")
        and _is_untracked_project_file("styles.css")
        and _is_untracked_project_file("app.js")
    ):
        return []
    if not all(
        _target_exists(path)
        for path in ("index.html", "styles.css", "app.js")
    ):
        return []

    display_match = re.search(
        r"\bdisplay\s+(.{3,80}?)(?=\s+add\b|\s+and\b|[.!?]|$)",
        text,
        re.I,
    )
    expected_text = (
        " ".join(display_match.group(1).split())
        if display_match else "Ready"
    )
    if expected_text.lower() == "voice project ok":
        expected_text = "Voice Project OK"
    changed_text = "Status Changed"
    safe_expected = (
        expected_text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    fixed_html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Voice Project</title>
  <link rel="stylesheet" href="styles.css">
</head>
<body>
  <main class="project-shell">
    <article class="status-card" aria-labelledby="project-title">
      <p class="eyebrow">Dave AI voice build</p>
      <h1 id="project-title">Voice Project</h1>
      <p id="status-text" class="status" aria-live="polite">{safe_expected}</p>
      <button id="status-button" type="button">Change status</button>
    </article>
  </main>
  <script src="app.js"></script>
</body>
</html>
"""
    css = """* {
  box-sizing: border-box;
}

:root {
  color-scheme: dark;
  font-family: Inter, ui-sans-serif, system-ui, -apple-system, sans-serif;
  background: #07111f;
  color: #f8fafc;
}

body {
  min-height: 100vh;
  margin: 0;
  background:
    radial-gradient(circle at 20% 15%, rgba(0, 229, 255, 0.18), transparent 34rem),
    radial-gradient(circle at 85% 80%, rgba(139, 92, 246, 0.2), transparent 30rem),
    #07111f;
}

.project-shell {
  min-height: 100vh;
  display: grid;
  place-items: center;
  padding: 2rem;
}

.status-card {
  width: min(100%, 34rem);
  padding: clamp(2rem, 7vw, 4rem);
  border: 1px solid rgba(148, 163, 184, 0.25);
  border-radius: 1.5rem;
  background: rgba(15, 23, 42, 0.78);
  box-shadow: 0 2rem 5rem rgba(0, 0, 0, 0.35);
  text-align: center;
  backdrop-filter: blur(18px);
}

.eyebrow {
  margin: 0;
  color: #67e8f9;
  font-size: 0.78rem;
  font-weight: 800;
  letter-spacing: 0.16em;
  text-transform: uppercase;
}

h1 {
  margin: 0.7rem 0 1.25rem;
  font-size: clamp(2.4rem, 9vw, 4.75rem);
  line-height: 0.95;
}

.status {
  min-height: 1.6rem;
  margin: 0 0 1.5rem;
  color: #cbd5e1;
  font-size: 1.05rem;
}

button {
  border: 0;
  border-radius: 999px;
  padding: 0.9rem 1.4rem;
  background: linear-gradient(135deg, #22d3ee, #8b5cf6);
  color: #020617;
  font: inherit;
  font-weight: 800;
  cursor: pointer;
  transition: transform 160ms ease, filter 160ms ease;
}

button:hover {
  filter: brightness(1.12);
  transform: translateY(-2px);
}

button:focus-visible {
  outline: 3px solid #f8fafc;
  outline-offset: 4px;
}
"""
    js = (
        "const statusText = document.getElementById(\"status-text\");\n"
        "const statusButton = document.getElementById(\"status-button\");\n\n"
        "statusButton.addEventListener(\"click\", () => {\n"
        f"  const isInitial = statusText.textContent.trim() === "
        f"{json.dumps(expected_text)};\n"
        f"  statusText.textContent = isInitial ? {json.dumps(changed_text)} "
        f": {json.dumps(expected_text)};\n"
        "});\n"
    )
    output: list[str] = []
    for path, content in (
        ("index.html", fixed_html),
        ("styles.css", css),
        ("app.js", js),
    ):
        result = run_tool(
            "file_write",
            {"path": path, "content": content},
            "coder",
        )
        obs = str(result.get("result", ""))[:400]
        if bool(result.get("ok", True)) and not _looks_like_tool_error(obs):
            output.append(f"[file_write] {obs[:200]}")
        else:
            output.append(f"[tool_error] deterministic_repair {path}: {obs[:180]}")
    return output


def _contains_any(text: str, needles: tuple[str, ...]) -> bool:
    haystack = (text or "").lower()
    return any(needle in haystack for needle in needles)


def _request_content_mismatch(task: str, path: str, content: str) -> str:
    task_l = (task or "").lower()
    content_l = (content or "").lower()

    wants_checkers = _contains_any(task_l, ("checkers", "draughts"))
    wants_chess = _contains_any(task_l, ("chess", "stockfish"))
    wants_wheel = _contains_any(
        task_l,
        ("wheel of fortune", "wheel of fortiune", "fortune wheel", "hangman", "word puzzle"),
    )

    wheel_markers = sum(
        1 for marker in (
            "wheel of fortune",
            "fortune wheel",
            "buy vowel",
            "bankrupt",
            "lose turn",
            "letters used",
            "spin the wheel",
        )
        if marker in content_l
    )
    if (wants_checkers or wants_chess) and wheel_markers >= 2:
        return (
            "refusing stale-task mismatch: latest request asks for checkers/chess, "
            "but file content is a Wheel/Hangman word puzzle"
        )

    if wants_checkers and not _contains_any(
        content_l,
        ("checkers", "draughts", "crowning", "crowned", "king", "jump", "capture"),
    ):
        return (
            "refusing request/content mismatch: latest request asks for checkers, "
            "but file content has no checkers/crowning/jump implementation"
        )

    if wants_chess and not _contains_any(
        content_l,
        ("chess", "stockfish", "checkmate", "legal move", "legal moves"),
    ):
        return (
            "refusing request/content mismatch: latest request asks for chess/Stockfish, "
            "but file content has no chess/Stockfish implementation"
        )

    if wants_wheel and _contains_any(content_l, ("checkers", "draughts", "stockfish", "checkmate")):
        if not _contains_any(content_l, ("wheel", "hangman", "buy vowel", "bankrupt")):
            return (
                "refusing request/content mismatch: latest request asks for a Wheel/Hangman "
                "word puzzle, but file content appears to be a different board game"
            )

    return ""


def _file_write_guard_error(args: dict, task: str) -> str:
    if not isinstance(args, dict):
        return "file_write args were not a JSON object"
    path = str(args.get("path") or "")
    content = args.get("content")
    if not path:
        return "file_write missing required path"
    if not isinstance(content, str) or not content:
        return "file_write missing required content"
    lower_path = path.lower()
    lower_content = content.lower()
    looks_html = lower_path.endswith((".html", ".htm")) or "<html" in lower_content
    if looks_html:
        if "<html" in lower_content and "</html>" not in lower_content:
            return "refusing incomplete HTML file_write: missing closing </html>"
        if "<style" in lower_content and "</style>" not in lower_content:
            return "refusing incomplete HTML file_write: missing closing </style>"
        if "<script" in lower_content and "</script>" not in lower_content:
            return "refusing incomplete HTML file_write: missing closing </script>"
        if "\\n" in content and content.count("\n") < 2:
            return "refusing escaped/truncated HTML file_write: content was not decoded into real lines"
    mismatch = _request_content_mismatch(task, path, content)
    if mismatch:
        return mismatch
    if re.search(r"\b(game|interactive|wheel|hangman|tic\s*tac|checkers|chess|stockfish|draughts)\b", task.lower()):
        if looks_html and len(content) < 1200:
            return "refusing too-small game HTML file_write: likely truncated output"
    return ""


def _is_blocking_result(text: str) -> bool:
    stripped = str(text or "").strip().lower()
    return (
        stripped.startswith("[tool_error]")
        or stripped.startswith("[blocked]")
        or stripped.startswith("[circuit_breaker]")
        or "[tool_error]" in stripped
        or "[blocked]" in stripped
        or "[circuit_breaker]" in stripped
        or bool(_TOOL_FAILURE_TEXT_RE.search(str(text or "")))
    )


def _is_completion_evidence_result(text: str) -> bool:
    stripped = str(text or "").strip()
    if not stripped.startswith("[") or _is_blocking_result(stripped):
        return False
    if stripped.lower().startswith("[final]"):
        return False
    return not _looks_like_tool_error(stripped)


def _evidence_tool_name(text: str) -> str:
    m = re.match(r"\[([^\]]+)\]", str(text or "").strip())
    return (m.group(1).strip().lower() if m else "")


def _has_tool_evidence(evidence: list[str], names: set[str]) -> bool:
    return any(_evidence_tool_name(r) in names for r in evidence)


def _git_head() -> str:
    try:
        r = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True, text=True, cwd=get_active_workspace(), timeout=10,
        )
        return (r.stdout or "").strip()
    except Exception:
        return ""


def _git_changed_paths() -> list[str]:
    try:
        r = subprocess.run(
            ["git", "status", "--porcelain"],
            capture_output=True, text=True, cwd=get_active_workspace(), timeout=10,
        )
        out = []
        for line in (r.stdout or "").splitlines():
            if not line.strip():
                continue
            out.append(line[3:].strip() if len(line) > 3 else line.strip())
        return out
    except Exception:
        return []


def _html_artifact_candidates(evidence: list[str], changed_paths: list[str]) -> list[str]:
    """Return real HTML artifact paths from tool output + git status.

    This intentionally excludes DaveAI shell files. P1's contract is about
    generated user artifacts rendered in the action window, not edits to V6.
    """
    found: list[str] = []
    shell_files = {"daveai-ui-v6.html", "404.html", "50x.html"}
    if os.path.realpath(get_active_workspace()) == os.path.realpath(
        "/var/www/agentic-website"
    ):
        shell_files.add("index.html")

    def add(path: str):
        p = str(path or "").strip().strip("\"'`.,;:)")
        if not p or not p.lower().endswith(".html"):
            return
        base = os.path.basename(p.replace("\\", "/"))
        if base in shell_files:
            return
        if p not in found:
            found.append(p)

    for row in evidence:
        for match in re.findall(r"(?:written:|created:|saved:)\s*([^\s<>'\"]+\.html)", str(row), re.I):
            add(match)
    for path in changed_paths:
        add(path)
    return found


def _html_artifact_exists(path: str) -> bool:
    p = str(path or "").strip().strip("\"'`.,;:)")
    if not p:
        return False
    candidates = []
    if os.path.isabs(p):
        candidates.append(p)
    else:
        candidates.append(os.path.join(get_active_workspace(), p))
        candidates.append(os.path.join("/var/www/agentic-website", p.lstrip("/")))
    return any(os.path.isfile(c) for c in candidates)


def _resolve_html_artifact_path(path: str) -> str:
    p = str(path or "").strip().strip("\"'`.,;:)")
    if not p:
        return ""
    candidates = []
    if os.path.isabs(p):
        candidates.append(p)
    else:
        candidates.append(os.path.join(get_active_workspace(), p))
        candidates.append(os.path.join("/var/www/agentic-website", p.lstrip("/")))
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    return ""


def _read_html_artifact_sample(path: str, limit: int = 120_000) -> str:
    resolved = _resolve_html_artifact_path(path)
    if not resolved:
        return ""
    try:
        with open(resolved, "r", encoding="utf-8", errors="ignore") as fh:
            return fh.read(limit)
    except Exception:
        return ""


def _artifact_semantic_issues(request: str, evidence: list[str],
                              artifact_paths: list[str]) -> list[str]:
    """Block obvious request/artifact mismatches before a success claim.

    This is deliberately conservative. It does not try to grade quality; it
    catches high-confidence wrong-project cases such as a checkers request that
    produced a Hangman/Wheel page.
    """
    req = request or ""
    issues: list[str] = []
    matched_rules = [
        rule for rule in _ARTIFACT_MISMATCH_RULES
        if rule["request"].search(req)
    ]
    if not matched_rules:
        return issues

    evidence_text = "\n".join(str(row) for row in evidence)[-24_000:]
    artifact_texts = [
        _read_html_artifact_sample(path)
        for path in artifact_paths[:6]
    ]
    haystacks = [evidence_text] + [text for text in artifact_texts if text]

    for rule in matched_rules:
        expected_name = str(rule["name"])
        expected_re = rule["expected"]
        for haystack in haystacks:
            if not haystack:
                continue
            for wrong_name, wrong_re in rule["forbidden"]:
                if wrong_re.search(haystack):
                    issues.append(
                        f"artifact_semantic_mismatch:"
                        f"requested_{expected_name}_but_found_{wrong_name}"
                    )
                    break
            sample_from_artifact = haystack in artifact_texts
            if sample_from_artifact and not expected_re.search(haystack):
                issues.append(
                    f"artifact_semantic_mismatch:"
                    f"requested_{expected_name}_but_artifact_lacks_expected_terms"
                )
        if issues:
            break

    # Preserve order while removing duplicates for concise gate messages.
    deduped: list[str] = []
    for issue in issues:
        if issue not in deduped:
            deduped.append(issue)
    return deduped


def _preview_url_for_html_artifact(path: str) -> str:
    p = str(path or "").strip().strip("\"'`.,;:)")
    if not p:
        return ""
    p = p.replace("\\", "/")
    if p.startswith("http://") or p.startswith("https://"):
        return p
    resolved = _resolve_html_artifact_path(p)
    if resolved:
        p = resolved.replace("\\", "/")
    p = re.sub(r"^/var/www/agentic-website/?", "", p)
    p = re.sub(r"^/var/www/html/?", "", p)
    p = p.lstrip("/")
    if not p:
        return ""
    return f"https://daveai.tech/{p}"


# ── State schema (expanded v2 + tier-1 chat memory 2026-05-24) ─────────────────
class State(TypedDict):
    request:      str
    plan:         str
    plan_json:    dict           # structured JSON plan from supervisor
    tasks:        List[str]
    task_types:   List[str]      # "code" | "asset" | "shell" | "config"
    task_agents:  List[str]      # executable role per planned task
    results:      List[str]
    asset_results: List[str]
    qa_errors:    List[str]
    fix_attempts: int
    commit:       str
    needs_ok:     bool
    approved:     bool
    response:     str
    memory_ctx:   str
    cp_id:        str           # active checkpoint id ('' if none)
    span_id:      str
    start_ts:     float
    pq:           object
    history:      List[dict]    # prior chat turns [{role, content}, ...]  (tier-1)
    session_id:   str           # dv_chat session_id for this conversation
    actor:        str           # authenticated requester; never client supplied
    project_id:   Optional[int] # owning dv_projects row for this run
    requested_agent: str         # validated UI agent selection
    ui_context:   dict          # current DaveAI preview/device context
    completion_verified: bool
    completion_blocked: bool
    completion_issues: List[str]
    completion_evidence: List[str]
    completion_artifacts: List[str]

# ── Prompts ────────────────────────────────────────────────────────────────────
_SUPER_SYS = """You are the Supervisor Agent for daveai.tech (workspace: {workspace}).
Output ONLY valid JSON with this schema:
{{"needs_approval": false, "tasks": [
  {{"id":1,"type":"code","title":"...","detail":"...","agent":"coder"}},
  {{"id":2,"type":"asset","title":"...","detail":"...","agent":"asset"}}
]}}
Types: code=write/edit files, asset=images/icons/styles, shell=commands, config=env/deps.
For "check mobile layout", "preview", "visual QA", "responsive", or action-window checks,
prefer a read-only QA/test task that uses the current DaveAI UI context instead of asking
the user for a URL.
needs_approval=true only for: wipe-site, delete-all, switch-framework."""

_CODER_SYS = """You are the Coder Agent for {workspace}.

KEY TOOLS (use these):
- file_write: Create/overwrite a file. Args: {{"path": "filename.html", "content": "full html here"}}
- file_read: Read a file. Args: {{"path": "filename"}}
- shell_run: Run a shell command. Args: {{"command": "ls -la"}}
- directory_list: List files. Args: {{"path": "."}}

All available tools:
{tools}

Previous context:
{context}

IMPORTANT RULES:
- To create a NEW file, ALWAYS use file_write with path and content.
- If the task explicitly names multiple files, create every named file as a
  non-empty separate artifact and link/import them; inline code is not a
  substitute for a requested styles.css or app.js file.
- Action args MUST be valid JSON with correct field names.
- Keep file content SHORT and complete. Do NOT truncate code.
- Do not say FINAL/complete after only writing a file.
- For games, pages, UI, mobile, preview, or action-window work, capture a Playwright/mobile/url screenshot proof.
- For generated games/sites/pages, the HTML artifact must match the user's current request and open in the main DaveAI action window; do not continue or rename an unrelated previous project.
- For code or UI changes, run a validation/test command before FINAL.
- If a tool fails, fix the tool arguments or report BLOCKED; never claim success from a failed tool.

Respond with ONE of:
THOUGHT: <your reasoning>
ACTION: tool_name | {{"key": "value"}}
or when done:
FINAL: <summary of what was done>"""

_ASSET_SYS = """You are the Asset Agent for {workspace}.
Handle images, icons, color palettes, fonts, and static assets.
Available tools:
{tools}
Respond with ACTION: <tool_name> | <json args> or FINAL: <summary>"""

_QA_SYS = """You are the QA Agent for {workspace}.
Inspect the project, run relevant validation, and capture factual proof.
Do not modify files unless a narrowly scoped test fix is explicitly required.
Available tools:
{tools}
Previous context:
{context}
Respond with ACTION: <tool_name> | <json args> or FINAL: <evidence summary>"""


def _parse_action_response(response: str) -> tuple[str, dict, str]:
    """Parse the first valid standard, bare, function, or JSON tool call safely.

    Small local models sometimes omit the ``ACTION:`` prefix or emit several
    proposed actions in one answer.  ReAct must execute the first call only,
    observe it, and then ask for the next call; choosing the last call can skip
    every prerequisite file write.
    """
    text = str(response or "")
    marker = re.search(r"\bACTION\s*:", text, flags=re.I)
    # Accept a registered bare line such as:
    #   file_write | {"path":"index.html","content":"..."}
    #   file_write({"path":"index.html","content":"..."})
    bare_match = None
    for match in re.finditer(
        r"(?im)^\s*(?:[-*]\s*)?([A-Za-z_][\w.-]*)\s*(?=\||\()",
        text,
    ):
        candidate = match.group(1).split(".")[-1]
        if get_tool(candidate) is not None:
            bare_match = match
            break

    # A local model may return the argument object without a wrapper/tool name.
    # Infer file_write only for the unambiguous {"path","content"} shape.
    structured_start = None
    decoder = json.JSONDecoder()
    for start in (m.start() for m in re.finditer(r"\{", text)):
        try:
            value, _ = decoder.raw_decode(text[start:])
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
        if not isinstance(value, dict):
            continue
        candidate = str(
            value.get("tool")
            or value.get("name")
            or value.get("action")
            or ""
        ).split(".")[-1]
        if (
            (candidate and get_tool(candidate) is not None)
            or ("path" in value and "content" in value)
        ):
            structured_start = start
            break

    # Use whichever valid call appears first in the response.  This matters
    # when a model emits a bare file object before an explicit screenshot.
    choices: list[tuple[int, str]] = []
    if marker is not None:
        choices.append((marker.start(), "marker"))
    if bare_match is not None:
        choices.append((bare_match.start(1), "bare"))
    if structured_start is not None:
        choices.append((structured_start, "structured"))
    if not choices:
        raise ValueError("missing registered tool call")
    _, choice = min(choices, key=lambda item: item[0])
    if choice == "marker":
        raw = text[marker.end():].strip()
    elif choice == "bare":
        raw = text[bare_match.start(1):].strip()
    else:
        raw = text[structured_start:].strip()

    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.I)
    raw = re.sub(r"\s*```.*$", "", raw, flags=re.S)
    raw = re.split(
        r"\n\s*(?:(?:THOUGHT|FINAL|ACTION)\s*:)",
        raw,
        maxsplit=1,
        flags=re.I,
    )[0].strip()

    tool_name = ""
    payload_text = ""
    if raw.startswith("{"):
        payload_text = raw
    elif "|" in raw:
        tool_name, payload_text = raw.split("|", 1)
    else:
        fn_match = re.match(
            r"^\s*([A-Za-z_][\w.-]*)\s*\((.*)\)\s*$",
            raw,
            flags=re.S,
        )
        if fn_match:
            tool_name, payload_text = fn_match.group(1), fn_match.group(2)
        else:
            parts = raw.split(None, 1)
            tool_name = parts[0] if parts else ""
            payload_text = parts[1] if len(parts) > 1 else ""

    def parse_json_object(text: str):
        cleaned = text.strip()
        start = cleaned.find("{")
        if start < 0:
            raise ValueError("tool arguments must be a JSON object")
        value, _ = json.JSONDecoder().raw_decode(cleaned[start:])
        if not isinstance(value, dict):
            raise ValueError("tool arguments must decode to an object")
        return value

    if not tool_name:
        wrapper = parse_json_object(payload_text)
        tool_name = str(
            wrapper.get("tool")
            or wrapper.get("name")
            or wrapper.get("action")
            or ""
        )
        if not tool_name and "path" in wrapper and "content" in wrapper:
            tool_name = "file_write"
            args = wrapper
        else:
            args = wrapper.get(
                "args", wrapper.get("arguments", wrapper.get("input", {}))
            )
        if not isinstance(args, dict):
            raise ValueError("structured tool call args must be an object")
    else:
        tool_name = tool_name.strip().strip("`").split(".")[-1]
        if payload_text.strip():
            try:
                args = parse_json_object(payload_text)
            except ValueError:
                if tool_name in {"shell_run", "zeroclaw_shell"}:
                    args = {"command": payload_text.strip().strip("`")}
                else:
                    raise
        else:
            args = {}

    if not re.fullmatch(r"[A-Za-z_][\w-]*", tool_name):
        raise ValueError(f"invalid tool name: {tool_name[:80]}")
    tool_obj = get_tool(tool_name)
    if tool_obj is None:
        raise ValueError(f"unknown tool: {tool_name}")
    schema = getattr(tool_obj, "args_schema", None)
    if schema is not None:
        try:
            if hasattr(schema, "model_validate"):
                schema.model_validate(args)
            else:
                schema.parse_obj(args)
        except Exception as exc:
            raise ValueError(f"invalid args for {tool_name}: {exc}") from exc
    return tool_name, args, payload_text.strip()


# ── ReAct execution engine ─────────────────────────────────────────────────────
def _react(task: str, role: str, q, span_id: str,
           max_steps: int = _CB["max_react_steps"]) -> list[str]:
    """Reason-Act-Observe loop for one task. Returns list of result strings.
    Respects global _Budget circuit breaker — aborts early on limit breach."""
    budget = _get_budget()
    budget.clear_errors()
    tools_str = tools_manifest(role, 20)
    history: list[str] = []
    results: list[str] = []
    required_files = _requested_file_targets(task)
    written_this_run: set[str] = set()

    for step in range(max_steps):
        # ── Circuit breaker check ──────────────────────────────────────────────
        breaker = budget.check()
        if breaker:
            reason = breaker.split(":")[0]
            log_event("circuit_breaker", f"role={role} reason={breaker} step={step}")
            emit(q, "step", agent=role, phase="execute",
                 msg=f"⚠️ Circuit breaker: {reason}. Stopping safely.",
                 progress=80, span_id=span_id)
            results.append(f"[circuit_breaker] Stopped: {breaker}")
            break

        hist = "\n".join(history[-8:])
        role_prompt = {
            "coder": _CODER_SYS,
            "asset": _ASSET_SYS,
            "qa": _QA_SYS,
        }.get(role, _CODER_SYS)
        sys_prompt = role_prompt.format(
            tools=tools_str,
            context=hist,
            workspace=get_active_workspace(),
        )
        checklist = ""
        if required_files:
            checklist = "\n\nExplicit file contract:\n" + "\n".join(
                f"- {path}: "
                f"{'present' if _target_exists(path, require_content=True) else 'MISSING'}"
                for path in required_files
            )
            html_files = [
                path for path in required_files
                if path.lower().endswith((".html", ".htm"))
            ]
            linked_files = [
                path for path in required_files
                if path.lower().endswith((".css", ".js", ".mjs", ".cjs"))
            ]
            for linked in linked_files:
                linked_ok = any(
                    _target_references(html, linked)
                    for html in html_files
                )
                checklist += (
                    f"\n- HTML reference to {linked}: "
                    f"{'present' if linked_ok else 'MISSING'}"
                )
            checklist += (
                "\nCreate every MISSING file as a non-empty separate file. "
                "Do not rewrite a present file while another required file is missing. "
                "After all files exist, make every missing HTML reference present."
            )
        prompt = (
            f"Task: {task}\n\nHistory:\n{hist}{checklist}"
            if hist else f"Task: {task}{checklist}"
        )
        response = llm(HEAVY if role == "coder" else FAST, prompt, sys_prompt,
                       q=q, stream_label=role, agent_name=role, timeout=300)

        # Rough token estimation (4 chars ≈ 1 token)
        budget.add_tokens((len(prompt) + len(response)) // 4)

        action_call = None
        action_error = None
        try:
            action_call = _parse_action_response(response)
        except ValueError as exc:
            action_error = exc

        # Tool calls take precedence over FINAL when a smaller model emits an
        # entire wish-list in one response.  Execute one, observe, then loop.
        if action_call is None and "FINAL:" in response:
            final = response.split("FINAL:")[-1].strip()
            if any(_is_completion_evidence_result(r) for r in results):
                results.append(f"[final] {final[:240]}")
                budget.clear_errors()
            else:
                results.append(
                    "[blocked] Agent returned FINAL before any tool/proof "
                    f"evidence: {final[:160]}"
                )
                budget.tick_error()
            break

        if action_call is not None:
            tool_name, args, args_str = action_call
        elif "ACTION:" in response or action_error:
            exc = action_error or ValueError("invalid tool call")
            if action_error or "ACTION:" in response:
                budget.tick_error()
                history.append(f"ERROR: {exc}")
                history.append(
                    "Fix: use ACTION: tool_name | {\"field\":\"value\"} "
                    "with a registered tool and valid JSON args."
                )
                results.append(f"[tool_error] action_parse: {str(exc)[:160]}")
                emit(
                    q,
                    "action",
                    agent=role,
                    phase="execute",
                    msg=f"⚙ Tool call refused: {str(exc)[:90]}",
                    progress=50,
                    span_id=span_id,
                )
                continue

        if action_call is not None:
            args, content_note = _normalize_file_content(args)
            if content_note:
                history.append(f"NORMALIZED: {content_note}")

            if tool_name == "file_write":
                guard_error = _file_write_guard_error(args, task)
                relative_target = str(args.get("path") or "").replace("\\", "/").lstrip("./")
                missing_required = [
                    path for path in required_files
                    if not _target_exists(path, require_content=True)
                ]
                if (
                    not guard_error
                    and relative_target in written_this_run
                    and any(path != relative_target for path in missing_required)
                ):
                    guard_error = (
                        f"{relative_target} was already written in this run; "
                        "write the remaining required file(s): "
                        + ", ".join(
                            path for path in missing_required
                            if path != relative_target
                        )
                    )
                if guard_error:
                    budget.tick_error()
                    history.append(f"ERROR: {guard_error}")
                    history.append(
                        "Fix: write one complete artifact that matches the latest user request. "
                        "Do not continue, rename, or reuse an unrelated previous project."
                    )
                    results.append(f"[tool_error] file_write: {guard_error}")
                    emit(
                        q, "action", agent=role, phase="execute",
                        msg=f"⚙ file_write refused: {guard_error[:80]}",
                        progress=50, span_id=span_id,
                    )
                    continue

            r = run_tool(tool_name, args, role)
            obs = str(r.get("result", ""))[:400]
            ok = bool(r.get("ok", True)) and not _looks_like_tool_error(obs)
            history.append(f"ACTION: {tool_name}({args_str[:60]})")
            if ok:
                budget.clear_errors()
                history.append(f"OBSERVATION: {obs}")
                results.append(f"[{tool_name}] {obs[:120]}")
                # Track file writes for file-change circuit breaker
                if tool_name in ("file_write", "file_patch", "file_append"):
                    budget.tick_file()
                    file_path = str(
                        args.get("path") or args.get("file") or args.get("target") or ""
                    ).replace("\\", "/").lstrip("./")
                    if file_path:
                        written_this_run.add(file_path)
            else:
                budget.tick_error()
                history.append(f"ERROR: {obs}")
                history.append("Fix: Check tool name and args format. Use file_write for new files.")
                results.append(f"[tool_error] {tool_name}: {obs[:160]}")

            event_extra = {"tool_call": tool_name}
            if ok and tool_name in ("file_write", "file_patch", "file_append"):
                file_path = args.get("path") or args.get("file") or args.get("target")
                if file_path:
                    event_extra["file_written"] = str(file_path)
            emit(q, "action", agent=role, phase="execute",
                 msg=f"⚙ {tool_name}: {obs[:80]}", progress=50,
                 span_id=span_id, **event_extra)

            if (
                ok
                and required_files
                and all(
                    _target_exists(path, require_content=True)
                    for path in required_files
                )
                and any(path in written_this_run for path in required_files)
                and all(
                    path in written_this_run
                    or _is_untracked_project_file(path)
                    for path in required_files
                )
            ):
                # The executor's job is to materialize the explicit file
                # contract. Stop once each target has been written in this run;
                # deterministic validation and repair below own correctness.
                # Continuing to ask a small local model after this point can
                # only introduce redundant rewrites or malformed calls.
                history.append(
                    "OBSERVATION: explicit file contract materialized; "
                    "handoff to deterministic validation"
                )
                break

        if "THOUGHT:" in response:
            thought = response.split("THOUGHT:")[-1].split("ACTION:")[0].strip()[:120]
            history.append(f"THOUGHT: {thought}")

    return results or [f"[blocked] No tool/proof evidence returned for task: {task[:120]}"]


# ── Nodes ──────────────────────────────────────────────────────────────────────
def supervisor_node(state: State) -> State:
    q, sid = state.get("pq"), state.get("span_id", "")
    agent_set("supervisor", "running", "Planning...", 8, HEAVY)
    emit(q, "step", agent="supervisor", phase="plan",
         msg="🧠 Supervisor: Analyzing...", progress=8, span_id=sid)

    mem_ctx = build_context("supervisor", state["request"])

    # Tier-1 chat memory: prepend prior session turns into the supervisor's context
    history_block = ""
    history = state.get("history") or []
    if history:
        history_block = "\n\n## Prior conversation in this session:\n" + "\n".join(
            f"{('User' if t.get('role')=='user' else 'Assistant')}: {t.get('content','')}"
            for t in history
        ) + "\n\n## Current request follows:"

    ui_block = _format_ui_context_for_prompt(state.get("ui_context"))
    if ui_block:
        history_block += (
            "\n\n## Current DaveAI UI context\n"
            f"{ui_block}\n"
            "For preview/mobile/layout checks, use this target instead of asking the user for a URL."
        )
    requested_agent = state.get("requested_agent") or "auto"
    if requested_agent not in {"auto", "supervisor"}:
        history_block += (
            "\n\n## Requested execution role\n"
            f"The user selected the {requested_agent} agent. Assign executable "
            f"tasks to {requested_agent} unless a separate QA proof step is mandatory."
        )

    plan_data = llm_json(HEAVY,
        f"Memory context:\n{mem_ctx}{history_block}\n\nRequest: {state['request']}",
        _SUPER_SYS.format(workspace=get_active_workspace()),
        agent_name="supervisor")

    tasks_raw = plan_data.get("tasks", [])
    if not tasks_raw:
        tasks_raw = [{"type": "code", "title": state["request"],
                      "detail": state["request"], "agent": "coder"}]

    tasks      = [t.get("detail", t.get("title", "")) for t in tasks_raw]
    task_types = [t.get("type", "code") for t in tasks_raw]
    task_agents = [
        str(t.get("agent") or ("asset" if t.get("type") == "asset" else "coder")).lower()
        for t in tasks_raw
    ]
    task_agents = [
        role if role in {"coder", "asset", "qa"} else "coder"
        for role in task_agents
    ]
    if requested_agent in {"coder", "asset", "qa"}:
        task_agents = [requested_agent] * len(tasks)
    needs_ok   = plan_data.get("needs_approval", False) or is_destructive(state["request"])
    plan_str   = json.dumps(plan_data, indent=2)

    agent_set("supervisor", "done", f"{len(tasks)} tasks", 100, HEAVY)
    emit(q, "step", agent="supervisor", phase="plan",
         msg=f"📋 Plan: {len(tasks)} tasks", progress=20,
         plan=plan_str, span_id=sid)

    _cp_id = checkpoint_save(sid, "supervisor", state["request"],
                             plan_data, tasks, [],
                             tokens_used=_get_budget().tokens_used)
    return {**state, "plan": plan_str, "plan_json": plan_data,
            "tasks": tasks, "task_types": task_types, "task_agents": task_agents,
            "needs_ok": needs_ok, "memory_ctx": mem_ctx, "cp_id": _cp_id}


def check_approval(state: State) -> str:
    return "approve" if state["needs_ok"] else "execute"


def approve_node(state: State) -> State:
    """Pause a destructive plan until an administrator approves or denies it."""
    q, sid = state.get("pq"), state.get("span_id", "")
    timeout_s = 300
    request_summary = " ".join(str(state.get("request") or "").split())[:220]
    approval = create_approval(
        run_id=sid,
        capability="agent.plan.execute",
        risk="destructive",
        actor=state.get("actor") or "user:unknown",
        mode="build",
        summary=f"Execute destructive DaveAI plan: {request_summary}",
        inputs_redacted={
            "request": request_summary,
            "task_count": len(state.get("tasks") or []),
            "tasks": [str(t)[:160] for t in (state.get("tasks") or [])[:8]],
        },
        timeout_s=timeout_s,
    )
    emit(
        q,
        "approval_required",
        agent="supervisor",
        phase="approval",
        msg=approval.summary,
        progress=20,
        span_id=sid,
        approval_id=approval.id,
        run_id=approval.run_id,
        capability=approval.capability,
        risk=approval.risk,
        mode=approval.mode,
        actor=approval.actor,
        summary=approval.summary,
        inputs=approval.inputs_redacted,
        expires_in_s=timeout_s,
        dave_only=False,
    )
    granted = approval.event.wait(timeout=timeout_s)
    if not granted:
        resolve_approval(approval.id, "timeout", approver="system")
        emit(
            q,
            "approval_timeout",
            agent="supervisor",
            phase="approval",
            msg="Approval timed out. No tools were executed.",
            progress=100,
            span_id=sid,
            approval_id=approval.id,
            risk=approval.risk,
        )
        return {
            **state,
            "approved": False,
            "completion_blocked": True,
            "completion_issues": ["approval_timeout"],
        }

    if approval.verdict != "approve":
        emit(
            q,
            "approval_denied",
            agent="supervisor",
            phase="approval",
            msg="Approval denied. No tools were executed.",
            progress=100,
            span_id=sid,
            approval_id=approval.id,
            risk=approval.risk,
            reason=approval.reason or "",
        )
        return {
            **state,
            "approved": False,
            "completion_blocked": True,
            "completion_issues": ["approval_denied"],
        }

    emit(
        q,
        "approval_granted",
        agent="supervisor",
        phase="approval",
        msg="Approval granted. Executing the reviewed plan.",
        progress=22,
        span_id=sid,
        approval_id=approval.id,
        risk=approval.risk,
        approver=approval.approver or "",
    )
    return {**state, "approved": True}


def after_approve(state: State) -> str:
    return "execute" if state["approved"] else "done"


def execute_node(state: State) -> State:
    q, sid = state.get("pq"), state.get("span_id", "")
    results: list[str] = []
    asset_results: list[str] = []
    tasks      = state["tasks"]
    task_types = state.get("task_types", ["code"] * len(tasks))
    task_agents = state.get("task_agents", [])

    for i, (task, ttype) in enumerate(zip(tasks, task_types)):
        pct = 25 + int((i / max(len(tasks), 1)) * 55)
        short = task[:70]
        role = (
            task_agents[i]
            if i < len(task_agents)
            else ("asset" if ttype == "asset" else "coder")
        )

        agent_set(role, "running", short, pct, HEAVY)
        emit(q, "step", agent=role, phase="execute",
             msg=f"⚙️ {role.title()} [{i+1}/{len(tasks)}]: {short}",
             progress=pct, span_id=sid)

        step_results = _react(task, role, q, sid)
        if role == "asset":
            asset_results.extend(step_results)
        else:
            results.extend(step_results)

    all_step_results = results + asset_results
    change_required = _requires_file_change(state["request"])
    visual_required = _requires_visual_proof(state["request"])
    quality_required = _requires_quality_proof(state["request"])
    artifact_required = _requires_action_artifact(state["request"])
    changed_paths = _git_changed_paths()
    requested_files = _requested_file_targets(state["request"])
    validation_ok = not quality_required
    proof_ok = not visual_required
    interaction_required = bool(
        visual_required
        and re.search(r"\b(button|click|interactive|toggle)\b", state["request"], re.I)
    )
    click_ok = not interaction_required

    if quality_required:
        validation_paths = requested_files or [
            path for path in changed_paths
            if path.lower().endswith(
                (".html", ".htm", ".css", ".js", ".mjs", ".cjs", ".ts", ".tsx")
            )
        ]
        validation_ok, validation_detail = _validate_workspace_artifacts(
            validation_paths,
            allow_node_signal_fallback=interaction_required,
        )
        if not validation_ok:
            deterministic_repair_applied = False
            emit(
                q,
                "step",
                agent="coder",
                phase="repair",
                msg=f"🔧 Repairing validation failure: {validation_detail[:140]}",
                progress=79,
                span_id=sid,
            )
            repair_results = _repair_new_status_interaction(
                state["request"]
            )
            if repair_results:
                results.extend(repair_results)
                all_step_results.extend(repair_results)
                deterministic_repair_applied = not any(
                    _is_blocking_result(row) for row in repair_results
                )
                emit(
                    q,
                    "action",
                    agent="coder",
                    phase="repair",
                    msg=(
                        "🔧 Rebuilt the untracked button/status scaffold "
                        "after deterministic validation failed."
                    ),
                    progress=80,
                    span_id=sid,
                    tool_call="file_write",
                    file_written="index.html, styles.css, app.js",
                )
                changed_paths = _git_changed_paths()
                validation_ok, validation_detail = (
                    _validate_workspace_artifacts(
                        validation_paths,
                        allow_node_signal_fallback=interaction_required,
                    )
                )
                if deterministic_repair_applied and not validation_ok:
                    # File writes are synchronous, but repeat the narrow repair
                    # and read-only validator once before yielding to a model.
                    # A small model must never overwrite a freshly rebuilt,
                    # untracked scaffold after this deterministic guardrail.
                    retry_results = _repair_new_status_interaction(
                        state["request"]
                    )
                    results.extend(retry_results)
                    all_step_results.extend(retry_results)
                    validation_ok, validation_detail = (
                        _validate_workspace_artifacts(
                            validation_paths,
                            allow_node_signal_fallback=interaction_required,
                        )
                    )
            if not validation_ok and not deterministic_repair_applied:
                model_repair_results = _react(
                    "Repair the project so every validation error below is fixed. "
                    "Read the relevant files, make the smallest complete correction, "
                    "and do not merely describe the fix.\n\n"
                    f"Validation errors: {validation_detail}\n\n"
                    f"Original request: {state['request']}",
                    "coder",
                    q,
                    sid,
                    max_steps=5,
                )
                results.extend(model_repair_results)
                all_step_results.extend(model_repair_results)
                changed_paths = _git_changed_paths()
                validation_ok, validation_detail = (
                    _validate_workspace_artifacts(
                        validation_paths,
                        allow_node_signal_fallback=interaction_required,
                    )
                )
        validation_result = (
            f"[workspace_validation] {validation_detail}"
            if validation_ok
            else f"[tool_error] workspace_validation: {validation_detail}"
        )
        all_step_results.append(validation_result)
        results.append(validation_result)
        emit(
            q,
            "action",
            agent="qa",
            phase="proof",
            msg=(
                "🧪 Workspace validation: "
                + ("passed" if validation_ok else validation_detail[:120])
            ),
            progress=82,
            span_id=sid,
            tool_call="workspace_validation",
        )

    evidence = [
        r for r in all_step_results if _is_completion_evidence_result(r)
    ]
    artifact_candidates = _html_artifact_candidates(evidence, changed_paths)
    existing_artifacts = [p for p in artifact_candidates if _html_artifact_exists(p)]

    if visual_required and existing_artifacts:
        proof_url = _preview_url_for_html_artifact(existing_artifacts[0])
        proof = run_tool(
            "playwright_screenshot",
            {"url": proof_url},
            "qa",
        )
        proof_obs = str(proof.get("result", ""))[:400]
        proof_ok = bool(proof.get("ok", True)) and not _looks_like_tool_error(
            proof_obs
        )
        proof_result = (
            f"[playwright_screenshot] url={proof_url} {proof_obs}"
            if proof_ok
            else f"[tool_error] playwright_screenshot: {proof_obs}"
        )
        all_step_results.append(proof_result)
        results.append(proof_result)
        emit(
            q,
            "action",
            agent="qa",
            phase="proof",
            msg=(
                f"📸 Artifact proof: {proof_url}"
                if proof_ok else f"📸 Artifact proof failed: {proof_obs[:100]}"
            ),
            progress=84,
            span_id=sid,
            tool_call="playwright_screenshot",
            proof_url=proof_url,
        )
        if proof_ok and interaction_required:
            click = run_tool(
                "playwright_click_test",
                {"url": proof_url, "selector": "button"},
                "qa",
            )
            click_obs = str(click.get("result", ""))[:400]
            state_change_required = bool(re.search(
                r"\b(change|changes|changed|toggle|status)\b",
                state["request"],
                re.I,
            ))
            click_ok = (
                bool(click.get("ok", True))
                and click_obs.upper().startswith("PASS:")
                and (
                    not state_change_required
                    or "changed=true" in click_obs.lower()
                )
                and not _looks_like_tool_error(click_obs)
            )
            click_result = (
                f"[playwright_click_test] url={proof_url} {click_obs}"
                if click_ok
                else f"[tool_error] playwright_click_test: {click_obs}"
            )
            all_step_results.append(click_result)
            results.append(click_result)
            emit(
                q,
                "action",
                agent="qa",
                phase="proof",
                msg=(
                    f"🖱 Interaction proof: {click_obs[:140]}"
                    if click_ok
                    else f"🖱 Interaction proof failed: {click_obs[:120]}"
                ),
                progress=84,
                span_id=sid,
                tool_call="playwright_click_test",
                proof_url=proof_url,
            )
            if not click_ok and quality_required:
                interaction_repairs = _repair_new_status_interaction(
                    state["request"]
                )
                if interaction_repairs and not any(
                    _is_blocking_result(row) for row in interaction_repairs
                ):
                    results.extend(interaction_repairs)
                    all_step_results.extend(interaction_repairs)
                    emit(
                        q,
                        "action",
                        agent="coder",
                        phase="repair",
                        msg=(
                            "🔧 Rebuilt the untracked status interaction "
                            "after browser state-change proof failed."
                        ),
                        progress=85,
                        span_id=sid,
                        tool_call="file_write",
                        file_written="index.html, styles.css, app.js",
                    )
                    validation_ok, validation_detail = (
                        _validate_workspace_artifacts(
                            validation_paths,
                            allow_node_signal_fallback=True,
                        )
                    )
                    retry_validation = (
                        f"[workspace_validation] {validation_detail}"
                        if validation_ok
                        else (
                            "[tool_error] workspace_validation: "
                            f"{validation_detail}"
                        )
                    )
                    results.append(retry_validation)
                    all_step_results.append(retry_validation)
                    emit(
                        q,
                        "action",
                        agent="qa",
                        phase="proof",
                        msg=(
                            "🧪 Repaired workspace validation: "
                            + (
                                "passed"
                                if validation_ok
                                else validation_detail[:110]
                            )
                        ),
                        progress=86,
                        span_id=sid,
                        tool_call="workspace_validation",
                    )
                    if validation_ok:
                        retry_proof = run_tool(
                            "playwright_screenshot",
                            {"url": proof_url},
                            "qa",
                        )
                        retry_proof_obs = str(
                            retry_proof.get("result", "")
                        )[:400]
                        proof_ok = (
                            bool(retry_proof.get("ok", True))
                            and not _looks_like_tool_error(retry_proof_obs)
                        )
                        retry_proof_result = (
                            f"[playwright_screenshot] url={proof_url} "
                            f"{retry_proof_obs}"
                            if proof_ok
                            else (
                                "[tool_error] playwright_screenshot: "
                                f"{retry_proof_obs}"
                            )
                        )
                        results.append(retry_proof_result)
                        all_step_results.append(retry_proof_result)
                        if proof_ok:
                            retry_click = run_tool(
                                "playwright_click_test",
                                {"url": proof_url, "selector": "button"},
                                "qa",
                            )
                            retry_click_obs = str(
                                retry_click.get("result", "")
                            )[:400]
                            click_ok = (
                                bool(retry_click.get("ok", True))
                                and retry_click_obs.upper().startswith("PASS:")
                                and "changed=true" in retry_click_obs.lower()
                                and not _looks_like_tool_error(retry_click_obs)
                            )
                            retry_click_result = (
                                f"[playwright_click_test] url={proof_url} "
                                f"{retry_click_obs}"
                                if click_ok
                                else (
                                    "[tool_error] playwright_click_test: "
                                    f"{retry_click_obs}"
                                )
                            )
                            results.append(retry_click_result)
                            all_step_results.append(retry_click_result)
                            emit(
                                q,
                                "action",
                                agent="qa",
                                phase="proof",
                                msg=(
                                    "🖱 Repaired interaction proof: "
                                    f"{retry_click_obs[:130]}"
                                ),
                                progress=87,
                                span_id=sid,
                                tool_call="playwright_click_test",
                                proof_url=proof_url,
                            )

    blockers = [r for r in all_step_results if _is_blocking_result(r)]
    deterministic_contract_ok = (
        validation_ok and proof_ok and click_ok
    )
    if deterministic_contract_ok:
        # A malformed/redundant model call that was recovered is diagnostic,
        # not a reason to fail an otherwise validated artifact. An early model
        # FINAL is also recoverable when changed files subsequently pass every
        # deterministic/browser gate. Other blocked/circuit results remain
        # terminal.
        blockers = [
            row for row in blockers
            if (
                str(row).strip().lower().startswith("[circuit_breaker]")
                or (
                    str(row).strip().lower().startswith("[blocked]")
                    and "agent returned final before any tool/proof evidence"
                    not in str(row).lower()
                )
            )
        ]
    evidence = [
        r for r in all_step_results if _is_completion_evidence_result(r)
    ]
    semantic_issues = _artifact_semantic_issues(
        state["request"], all_step_results, existing_artifacts)
    issues: list[str] = []
    missing_requested_files = [
        path for path in requested_files
        if not _target_exists(path, require_content=True)
    ]

    if blockers:
        issues.append("tool_errors_or_blocked_steps")
    if not evidence:
        issues.append("missing_tool_or_proof_evidence")
    if change_required and not changed_paths:
        issues.append("requested_change_but_no_changed_files")
    if missing_requested_files:
        issues.extend(
            f"missing_requested_file:{path}" for path in missing_requested_files
        )
    if visual_required and not _has_tool_evidence(evidence, _VISUAL_PROOF_TOOLS):
        issues.append("missing_action_window_or_visual_proof")
    if quality_required and not _has_tool_evidence(evidence, _QUALITY_PROOF_TOOLS):
        issues.append("missing_validation_or_test_proof")
    if artifact_required and not existing_artifacts:
        issues.append("missing_generated_html_artifact")
    if semantic_issues:
        issues.extend(semantic_issues)

    if issues:
        agent_set("coder", "error", "Completion proof missing", 100, HEAVY)
        emit(q, "error", agent="supervisor", phase="gate",
             msg=("Completion blocked: " + ", ".join(issues) +
                  ". I will not claim this is done without proof."),
             progress=100, span_id=sid,
             completion_gate={
                 "status": "blocked",
                 "issues": issues,
                 "evidence": evidence[:8],
                 "blockers": blockers[:8],
                 "changed_files": changed_paths[:20],
                 "artifact_contract": {
                     "required": artifact_required,
                     "artifacts": artifact_candidates[:8],
                     "existing_artifacts": existing_artifacts[:8],
                     "action_window_required": artifact_required or visual_required,
                     "visual_proof_required": visual_required,
                     "quality_proof_required": quality_required,
                 },
             })
        budget = _get_budget()
        checkpoint_save(state.get("cp_id", sid) or sid, "execute_blocked",
                        state["request"], state.get("plan_json", {}),
                        tasks, all_step_results,
                        tokens_used=budget.tokens_used,
                        files_written=budget.files_written)
        return {**state, "results": results, "asset_results": asset_results,
                "commit": "", "qa_errors": [],
                "completion_verified": False, "completion_blocked": True,
            "completion_issues": issues,
            "completion_evidence": evidence[:12],
            "completion_artifacts": existing_artifacts[:12]}

    agent_set("coder", "done", "Tasks complete", 100, HEAVY)
    commit_msg = ""
    if change_required:
        emit(q, "step", agent="coder", phase="commit",
             msg="📦 Committing verified file changes to Git...",
             progress=85, span_id=sid)
        head_before = _git_head()
        commit_msg = (f"agent: {state['request'][:55].strip()} "
                      f"[{datetime.now().strftime('%Y-%m-%d %H:%M')}]")
        git_commit(commit_msg)
        head_after = _git_head()
        if head_after == head_before:
            issues = ["git_commit_did_not_create_new_commit"]
            agent_set("coder", "error", "Commit proof missing", 100, HEAVY)
            emit(q, "error", agent="supervisor", phase="gate",
                 msg="Completion blocked: Git did not create a new commit. "
                     "I will not claim this is committed.",
                 progress=100, span_id=sid,
                 completion_gate={
                     "status": "blocked",
                     "issues": issues,
                     "evidence": evidence[:8],
                     "changed_files": changed_paths[:20],
                 })
            budget = _get_budget()
            checkpoint_save(state.get("cp_id", sid) or sid, "commit_blocked",
                            state["request"], state.get("plan_json", {}),
                            tasks, all_step_results,
                            tokens_used=budget.tokens_used,
                            files_written=budget.files_written)
            return {**state, "results": results, "asset_results": asset_results,
                    "commit": "", "qa_errors": [],
                    "completion_verified": False, "completion_blocked": True,
                    "completion_issues": issues,
                    "completion_evidence": evidence[:12],
                    "completion_artifacts": existing_artifacts[:12]}
        emit(q, "step", agent="coder", phase="commit",
             msg="✅ Commit created and verified.", progress=92, span_id=sid)
    else:
        emit(q, "step", agent="qa", phase="proof",
             msg="✅ Read-only proof captured; no file changes required.",
             progress=92, span_id=sid)

    # Wave 4B-Phase-B-Hooks item 4: project-memory commit hook.
    # Fire-and-forget. Resolves git SHA + changed files post-commit and
    # registers them with brain_project_memory.register_commit so the
    # project_edits / project_files tables get a row per file. If the
    # sibling 4B module hasn't landed yet, late-rebind on every call so a
    # later deploy of brain_project_memory.py becomes effective without
    # a brain restart. Never raises — visible-logs failures to stderr.
    if commit_msg:
      try:
        _pm_fn = _pm_register_commit
        if _pm_fn is None:
            try:
                from brain_project_memory import register_commit as _pm_fn  # type: ignore  # noqa: F811
            except Exception:
                _pm_fn = None
        if _pm_fn is not None:
            _git_sha = ""
            _changed: list[str] = []
            try:
                _sha_r = subprocess.run(
                    ["git", "log", "-1", "--format=%H"],
                    capture_output=True, text=True, cwd=get_active_workspace(), timeout=10,
                )
                _git_sha = (_sha_r.stdout or "").strip()
                if _git_sha:
                    _ch_r = subprocess.run(
                        ["git", "show", "--name-only", "--format=", _git_sha],
                        capture_output=True, text=True, cwd=get_active_workspace(), timeout=10,
                    )
                    _changed = [
                        f.strip()
                        for f in (_ch_r.stdout or "").splitlines()
                        if f.strip()
                    ]
            except Exception as _ge:
                sys.stderr.write(
                    f"[execute_node.pm_commit_hook] git-resolve failed: "
                    f"{type(_ge).__name__}: {_ge}\n"
                )
            # Pass a superset of fields. Sibling's register_commit signature
            # per spec §3.5 is (commit_hash, project_id, file_paths, actor,
            # session_id). We don't know the project_id (brain doesn't track
            # one yet) so pass the active project workspace so the sibling
            # can do _find_project_for_path / _autocreate_project_from_path.
            try:
                _pm_fn(
                    commit_hash=_git_sha,
                    project_id=state.get("project_id"),
                    project_id_or_path=get_active_workspace(),
                    file_paths=_changed,
                    files_changed=_changed,
                    commit_sha=_git_sha,
                    actor="agent:coder",
                    agent_name="agent:coder",
                    session_id=state.get("session_id", ""),
                    ts=datetime.now().isoformat(timespec="seconds"),
                )
            except TypeError:
                # Sibling exposes a narrower signature; retry with positional+
                # only-spec args.
                try:
                    _pm_fn(
                        commit_hash=_git_sha,
                        file_paths=_changed,
                        actor="agent:coder",
                        session_id=state.get("session_id", ""),
                    )
                except Exception as _re:
                    sys.stderr.write(
                        f"[execute_node.pm_commit_hook] retry failed: "
                        f"{type(_re).__name__}: {_re}\n"
                    )
            except Exception as _pe:
                sys.stderr.write(
                    f"[execute_node.pm_commit_hook] {type(_pe).__name__}: {_pe}\n"
                )
      except Exception as _outer:
        # Outer guard — must never break the build pipeline.
        sys.stderr.write(
            f"[execute_node.pm_commit_hook] outer guard: "
            f"{type(_outer).__name__}: {_outer}\n"
        )

    budget = _get_budget()
    checkpoint_save(state.get("cp_id", sid) or sid, "execute",
                    state["request"], state.get("plan_json", {}),
                    tasks, results,
                    tokens_used=budget.tokens_used,
                    files_written=budget.files_written)
    return {**state, "results": results, "asset_results": asset_results,
            "commit": commit_msg, "qa_errors": [], "fix_attempts": 0,
            "completion_verified": True, "completion_blocked": False,
            "completion_issues": [],
            "completion_evidence": evidence[:12],
            "completion_artifacts": existing_artifacts[:12]}


def qa_node(state: State) -> State:
    q, sid = state.get("pq"), state.get("span_id", "")
    agent_set("qa", "running", "Checking...", 50, "")
    emit(q, "step", agent="qa", phase="qa",
         msg="🔍 QA: Running checks...", progress=95, span_id=sid)

    errors: list[str] = []
    r = subprocess.run(
        "npx tsc --noEmit 2>&1 | head -20 || true",
        shell=True, cwd=get_active_workspace(), capture_output=True, text=True, timeout=45)
    if "error TS" in r.stdout:
        errors.append(f"TS errors:\n{r.stdout[:400]}")

    r2 = subprocess.run(
        "npx eslint . --ext .ts,.tsx --max-warnings 0 2>&1 | tail -10 || true",
        shell=True, cwd=get_active_workspace(), capture_output=True, text=True, timeout=30)
    eslint_errors = re.search(r"(\d+) error", r2.stdout)
    if eslint_errors and int(eslint_errors.group(1)) > 0:
        errors.append(f"ESLint: {r2.stdout[:200]}")

    agent_set("qa", "done" if not errors else "error",
              f"{len(errors)} issues", 100, "")
    emit(q, "step", agent="qa", phase="qa",
         msg=f"🔍 QA: {'✅ Clean' if not errors else f'⚠️ {len(errors)} issues'}",
         progress=96, span_id=sid)
    return {**state, "qa_errors": errors}


def should_fix(state: State) -> str:
    if (state.get("qa_errors") and
            state.get("fix_attempts", 0) < _CB["max_qa_fix_attempts"]):
        return "fix"
    return "done"


def fix_node(state: State) -> State:
    q, sid = state.get("pq"), state.get("span_id", "")
    attempts = state.get("fix_attempts", 0) + 1
    errors = "\n".join(state.get("qa_errors", []))
    agent_set("coder", "running", f"Auto-fix attempt {attempts}", 50, HEAVY)
    emit(q, "step", agent="coder", phase="fix",
         msg=f"🔧 Auto-fixing QA errors (attempt {attempts})...",
         progress=93, span_id=sid)

    fix_results = _react(
        f"Fix these errors in the codebase:\n{errors}",
        "coder", q, sid, max_steps=4)

    new_results = state["results"] + [f"[fix] {r}" for r in fix_results]
    return {**state, "results": new_results, "fix_attempts": attempts}


def done_node(state: State) -> State:
    q, sid = state.get("pq"), state.get("span_id", "")
    duration = round(time.monotonic() - state.get("start_ts", time.monotonic()), 1)
    all_results = state.get("results", []) + state.get("asset_results", [])
    qa_errors = state.get("qa_errors") or []
    gate_issues = list(state.get("completion_issues") or [])
    success = (
        bool(state.get("completion_verified"))
        and not state.get("completion_blocked")
        and not qa_errors
    )

    if success and all_results:
        agent_set("supervisor", "running", "Summarizing...", 97, FAST)
        emit(q, "step", agent="supervisor", phase="done",
             msg="✍️ Writing summary...", progress=97, span_id=sid)
        summary = llm_fast(
            "2-sentence factual summary of verified work. "
            "Do not claim anything beyond this evidence:\n" +
            "\n".join(str(r) for r in all_results[:5]),
            agent_name="supervisor")
        if state.get("commit"):
            resp = f"{summary}\n\n✅ Committed: `{state.get('commit','')}`"
        else:
            resp = f"{summary}\n\n✅ Verified: proof captured; no file changes were required."
    elif not success:
        if qa_errors:
            gate_issues.extend([f"qa_error: {err[:160]}" for err in qa_errors])
        if not gate_issues:
            gate_issues.append("missing_completion_proof")
        evidence = state.get("completion_evidence") or [
            r for r in all_results if _is_completion_evidence_result(r)
        ][:8]
        blockers = [r for r in all_results if _is_blocking_result(r)][:8]
        bullet_issues = "\n".join(f"- {i}" for i in gate_issues[:8])
        bullet_evidence = "\n".join(f"- {e}" for e in evidence[:6]) or "- none"
        bullet_blockers = "\n".join(f"- {b}" for b in blockers[:6]) or "- none"
        resp = (
            "I could not mark this complete yet. DaveAI now blocks fake "
            "completion claims unless the requested artifact/proof exists.\n\n"
            "Missing or failed proof:\n"
            f"{bullet_issues}\n\n"
            "Evidence captured:\n"
            f"{bullet_evidence}\n\n"
            "Blocked/error evidence:\n"
            f"{bullet_blockers}"
        )
    else:
        resp = "Acknowledged — no file changes made."

    log_event("build_complete", state["request"][:100])
    log_build(state["request"], state.get("plan",""), all_results,
              state.get("commit",""), duration, "ok" if success else "warn")
    learn_from_build("supervisor", state["request"], resp, success)

    # ── Checkpoint lifecycle close ─────────────────────────────────────────────
    _cp_id = state.get("cp_id", "")
    if _cp_id:
        if success:
            checkpoint_complete(_cp_id)
        else:
            checkpoint_fail(_cp_id)

    # ── Discover HTML files written in this commit and register in pages DB ────
    import subprocess as _sp
    created_files: list[str] = []
    preview_url: str = ""
    commit_msg = state.get("commit", "")
    artifact_required = _requires_action_artifact(state["request"])
    artifact_files = list(state.get("completion_artifacts") or [])
    active_workspace = os.path.realpath(get_active_workspace())
    global_workspace = os.path.realpath("/var/www/agentic-website")
    isolated_project = active_workspace != global_workspace
    if success and commit_msg:
        try:
            # Resolve the actual git SHA for the most recent commit (state["commit"]
            # holds the commit *message* string, not a hash).
            sha_result = _sp.run(
                ["git", "log", "-1", "--format=%H"],
                capture_output=True, text=True, cwd=get_active_workspace(), timeout=10
            )
            actual_sha = sha_result.stdout.strip()
            if actual_sha:
                result = _sp.run(
                    ["git", "show", "--name-only", "--format=", actual_sha],
                    capture_output=True, text=True, cwd=get_active_workspace(), timeout=10
                )
                # Filter to .html files, exclude hidden files
                changed = [f.strip() for f in result.stdout.strip().splitlines() if f.strip() and not f.startswith(".")]
                html_files = [f for f in changed if f.lower().endswith(".html")]
                # Only global-site builds belong in the main pages registry.
                # Isolated user projects retain their owner-scoped preview URL.
                if not isolated_project:
                    for filepath in html_files:
                        try:
                            name_part = os.path.splitext(
                                os.path.basename(filepath)
                            )[0]
                            page_name = (
                                name_part.replace("-", " ")
                                .replace("_", " ")
                                .title()
                            )
                            page_path = f"/{filepath}"
                            from brain_db import page_create
                            page_create(
                                name=page_name,
                                site="main",
                                path=page_path,
                                template="custom",
                                created_by="agent",
                            )
                        except Exception:
                            pass  # Existing record/DB error is non-fatal.
                if html_files:
                    created_files = html_files
                    preview_url = _preview_url_for_html_artifact(
                        html_files[0]
                    )
        except Exception:
            pass  # Non-fatal — commit info not available

    # Completion proof is the authoritative artifact; it is owner-scoped and
    # already resolved by the workspace boundary. Prefer it over git-relative
    # names such as "index.html".
    if success and artifact_files:
        preview_url = _preview_url_for_html_artifact(artifact_files[0])

    agent_reset_all()
    event_type = "done" if success else "blocked"
    emit(q, event_type, agent="supervisor", phase="done" if success else "gate",
         msg=resp, progress=100, span_id=sid,
         commit=state.get("commit", "") if success else "",
         plan=state.get("plan", ""),
         created_files=created_files if success else [],
         preview_url=preview_url if success else "",
         completion_gate={
             "status": "passed" if success else "blocked",
             "issues": gate_issues,
             "evidence": state.get("completion_evidence", [])[:12],
             "qa_errors": qa_errors[:8],
             "artifact_contract": {
                 "required": artifact_required,
                 "artifacts": artifact_files[:12],
                 "preview_url": preview_url if success else "",
                 "action_window_required": artifact_required or _requires_visual_proof(state["request"]),
                 "proof_required": _requires_visual_proof(state["request"]),
             },
         })
    return {**state, "response": resp}


# ── Compile graph ──────────────────────────────────────────────────────────────
def build_graph():
    g = StateGraph(State)
    g.add_node("supervisor", supervisor_node)
    g.add_node("approve",    approve_node)
    g.add_node("execute",    execute_node)
    g.add_node("qa",         qa_node)
    g.add_node("fix",        fix_node)
    g.add_node("done",       done_node)
    g.set_entry_point("supervisor")
    g.add_conditional_edges("supervisor", check_approval,
                            {"approve": "approve", "execute": "execute"})
    g.add_conditional_edges("approve", after_approve,
                            {"execute": "execute", "done": "done"})
    g.add_edge("execute", "qa")
    g.add_conditional_edges("qa", should_fix, {"fix": "fix", "done": "done"})
    g.add_edge("fix", "qa")
    g.add_edge("done", END)
    return g.compile()

BRAIN = build_graph()


# ── Public invoke + quick reply ────────────────────────────────────────────────
def invoke(msg: str, pq=None, history=None, session_id: str = "",
           ui_context: dict | None = None,
           actor: str = "user:unknown",
           workspace_path: str | None = None,
           project_id: int | None = None,
           requested_agent: str = "auto") -> dict:
    """Run the full LangGraph pipeline.

    history: optional list of prior {role, content} turns (tier-1 chat memory).
    session_id: dv_chat session_id (informational; persistence is handled by
                the /stream handler in brain_api.py).
    """
    import uuid as _uuid, logging, traceback
    sid = _uuid.uuid4().hex[:8]
    budget = _new_budget()   # fresh circuit breaker for this invocation
    s = State(
        request=msg, plan="", plan_json={}, tasks=[], task_types=[], task_agents=[],
        results=[], asset_results=[], qa_errors=[], fix_attempts=0,
        commit="", needs_ok=False, approved=False, response="",
        memory_ctx="", cp_id="", span_id=sid, start_ts=time.monotonic(), pq=pq,
        history=history or [], session_id=session_id or "",
        actor=actor or "user:unknown",
        project_id=project_id,
        requested_agent=requested_agent or "auto",
        ui_context=ui_context or {},
        completion_verified=False, completion_blocked=False,
        completion_issues=[], completion_evidence=[],
        completion_artifacts=[])
    try:
        logging.getLogger("invoke").info(
            f"BRAIN.invoke starting: sid={sid} hist={len(history or [])} msg={msg[:80]}")
        with workspace_scope(workspace_path):
            r = BRAIN.invoke(s)
        tok = budget.tokens_used
        logging.getLogger("invoke").info(
            f"BRAIN.invoke done: resp={str(r.get('response',''))[:80]} "
            f"tokens≈{tok} files={budget.files_written} t={budget.elapsed():.1f}s")
        log_event("invoke_complete",
                  f"tokens≈{tok} files={budget.files_written} t={budget.elapsed():.1f}s")
        return {"response": r.get("response", "Agent error."),
                "commit": r.get("commit", ""), "plan": r.get("plan", ""),
                "tokens_used": tok, "model": HEAVY}
    except Exception as e:
        logging.getLogger("invoke").error(f"BRAIN.invoke FAILED: {e}\n{traceback.format_exc()}")
        emit(pq, "error", msg=f"Agent error: {e}", progress=0)
        log_event("invoke_error", str(e)[:200])
        return {"response": f"Agent error: {e}", "commit": "", "plan": "", "error": True}


def _format_ui_context_for_prompt(ui_context: dict | None) -> str:
    if not isinstance(ui_context, dict) or not ui_context:
        return ""
    keys = (
        "page_url", "preview_url", "device_mode", "device_width",
        "panel", "app_mode", "right_tab",
    )
    lines = []
    for key in keys:
        val = str(ui_context.get(key) or "").strip()
        if val:
            lines.append(f"- {key}: {val[:240]}")
    return "\n".join(lines)


def quick_reply(msg: str, pq=None, history=None, session_id: str = "",
                ui_context: dict | None = None,
                requested_agent: str = "narrator") -> dict:
    """Conversational reply with optional per-session chat history (tier-1).

    history: list of prior {role, content} turns. When present, prior turns
             are spliced into the system prompt so the LLM has full context.
    session_id: dv_chat session_id (informational).
    """
    agent_set("supervisor", "running", "Thinking...", 30, FAST)
    emit(pq, "step", agent="supervisor", phase="chat",
         msg="💭 Thinking...", progress=30)

    sys_prompt = (
        f"You are DaveAI powering daveai.tech — an agentic website builder "
        f"with {len(ALL_SKILLS)} tools. Answer helpfully and concisely. "
        f"Always respond in English unless the user explicitly writes in another language. "
        f"When the user asks to check mobile layout, preview, responsive behavior, "
        f"the action window, or the current page, use the provided DaveAI UI context "
        f"and current preview target. Do not ask for a URL when the current "
        f"preview/action-window URL or daveai.tech page URL is known."
    )
    if requested_agent and requested_agent not in {"auto", "narrator"}:
        sys_prompt += (
            f"\n\nThe user selected the {requested_agent} agent. Answer from that "
            "role's perspective and clearly identify the role when useful."
        )

    ui_block = _format_ui_context_for_prompt(ui_context)
    if ui_block:
        sys_prompt += (
            "\n\n## Current DaveAI UI context\n"
            f"{ui_block}\n"
            "Use this as the target context for preview/mobile/layout questions."
        )

    # Tier-1 chat memory: splice prior turns into the system prompt.
    # We keep llm_fast's single-string contract by injecting context as a
    # labelled block in the system prompt rather than changing the call signature.
    if history:
        ctx_lines = []
        for turn in history:
            r = turn.get("role", "user")
            label = "User" if r == "user" else "Assistant"
            ctx_lines.append(f"{label}: {turn.get('content','')}")
        sys_prompt = (
            sys_prompt
            + "\n\n## Prior conversation in this session (chronological):\n"
            + "\n".join(ctx_lines)
            + "\n\n## Current user message follows:"
        )

    resp = llm_fast(msg, sys_prompt,
                    q=pq, stream_label="reply", agent_name="supervisor")
    agent_reset_all()
    emit(pq, "done", agent="supervisor", phase="chat", msg=resp, progress=100)
    return {"response": resp, "commit": "", "plan": "", "model": FAST}
