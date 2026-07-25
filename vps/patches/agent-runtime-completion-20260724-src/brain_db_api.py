"""brain_db_api.py — REST API routes for /db/* endpoints.
Provides session tracking, analytics, user profiles, chat messages,
projects, game data (players, hiscores, progress), dashboard stats.
Uses SQLite via brain_db.get_db().
"""
import json, os, re, shutil, subprocess, uuid
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from brain_db import get_db, log_event
from brain_users import get_user_from_token

router = APIRouter(prefix="/db", tags=["db-api"])
user_security = HTTPBearer(auto_error=False)
PROJECT_WORKSPACE_ROOT = os.path.realpath(
    os.getenv(
        "DAVEAI_PROJECT_WORKSPACE_ROOT",
        "/var/www/agentic-website/user-projects",
    )
)


def require_authenticated_user(
    creds: Optional[HTTPAuthorizationCredentials] = Depends(user_security),
) -> dict:
    """Resolve the signed-in user without trusting client-supplied identity."""
    if not creds or not creds.credentials:
        raise HTTPException(status_code=401, detail="Authentication required")
    user = get_user_from_token(creds.credentials)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return user


def require_admin_user(
    user: dict = Depends(require_authenticated_user),
) -> dict:
    """Require a signed-in DaveAI administrator for operational data."""
    if user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Admin access required")
    return user


def _project_slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(name or "").lower()).strip("-")
    return (slug or "project")[:48]


def _project_preview_url(owner_id: int, project_id: int, slug: str) -> str:
    return (
        f"https://daveai.tech/user-projects/"
        f"user-{owner_id}/{project_id}-{slug}/"
    )


def _project_workspace_path(owner_id: int, project_id: int, slug: str) -> str:
    candidate = os.path.realpath(
        os.path.join(
            PROJECT_WORKSPACE_ROOT,
            f"user-{owner_id}",
            f"{project_id}-{slug}",
        )
    )
    if (
        candidate == PROJECT_WORKSPACE_ROOT
        or not candidate.startswith(PROJECT_WORKSPACE_ROOT + os.sep)
    ):
        raise ValueError("Project workspace escaped the configured root")
    return candidate


def _initialize_project_workspace(
    owner_id: int,
    project_id: int,
    name: str,
) -> tuple[str, str, str]:
    """Create an isolated folder and a local Git repository for one project."""
    slug = _project_slug(name)
    workspace = _project_workspace_path(owner_id, project_id, slug)
    preview_url = _project_preview_url(owner_id, project_id, slug)
    os.makedirs(workspace, mode=0o755, exist_ok=True)
    # Project previews are intentionally public static artifacts.  Keep only
    # the owner project path traversable by nginx; protected files are still
    # excluded by the dedicated /user-projects route and editor path policy.
    owner_root = os.path.dirname(workspace)
    os.chmod(PROJECT_WORKSPACE_ROOT, 0o755)
    os.chmod(owner_root, 0o755)
    os.chmod(workspace, 0o755)

    readme = os.path.join(workspace, "README.md")
    if not os.path.exists(readme):
        with open(readme, "w", encoding="utf-8") as handle:
            handle.write(
                f"# {name}\n\n"
                "Created by DaveAI. Project files stay isolated in this workspace.\n"
            )
    gitignore = os.path.join(workspace, ".gitignore")
    if not os.path.exists(gitignore):
        with open(gitignore, "w", encoding="utf-8") as handle:
            handle.write("node_modules/\ndist/\n.env\n*.log\n")

    if not os.path.isdir(os.path.join(workspace, ".git")):
        initialized = subprocess.run(
            ["git", "init", "-b", "main"],
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=20,
        )
        if initialized.returncode != 0:
            fallback = subprocess.run(
                ["git", "init"],
                cwd=workspace,
                capture_output=True,
                text=True,
                timeout=20,
            )
            if fallback.returncode != 0:
                raise RuntimeError(
                    fallback.stderr.strip() or "Could not initialize project Git repository"
                )
        subprocess.run(
            ["git", "add", "README.md", ".gitignore"],
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=20,
        )
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=DaveAI",
                "-c",
                "user.email=agent@daveai.tech",
                "commit",
                "-m",
                "chore: initialize DaveAI project",
            ],
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=20,
        )
    return slug, workspace, preview_url


def _project_public(row: dict, *, include_workspace: bool = False) -> dict:
    project = dict(row)
    if not include_workspace:
        project.pop("workspace_path", None)
    return project


def create_project_record(
    user: dict,
    name: str,
    url: str = "",
    category: str = "web",
    status: str = "draft",
) -> dict:
    """Create a project row and its isolated workspace as one logical action."""
    owner_id = int(user["user_id"])
    clean_name = " ".join(str(name or "").split())[:80]
    if not clean_name:
        raise HTTPException(400, "name required")
    db = get_db()
    db.execute(
        """
        INSERT INTO dv_projects
            (user_id, name, url, category, status, slug, workspace_path,
             preview_url, updated_at)
        VALUES (?,?,?,?,?,?,?,?,datetime('now'))
        """,
        (owner_id, clean_name, str(url or "")[:500], category, status, "", "", ""),
    )
    db.commit()
    project_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    db.close()

    workspace = ""
    try:
        slug, workspace, preview_url = _initialize_project_workspace(
            owner_id, project_id, clean_name
        )
        db = get_db()
        db.execute(
            """
            UPDATE dv_projects
            SET slug=?, workspace_path=?, preview_url=?,
                url=CASE WHEN url='' THEN ? ELSE url END,
                updated_at=datetime('now')
            WHERE id=?
            """,
            (slug, workspace, preview_url, preview_url, project_id),
        )
        db.commit()
        row = db.execute(
            "SELECT * FROM dv_projects WHERE id=?", (project_id,)
        ).fetchone()
        db.close()
        log_event(
            "project_workspace_create",
            f"id={project_id} owner={owner_id} path={workspace}",
        )
        return dict(row)
    except Exception as exc:
        db = get_db()
        db.execute("DELETE FROM dv_projects WHERE id=?", (project_id,))
        db.commit()
        db.close()
        if workspace and workspace.startswith(PROJECT_WORKSPACE_ROOT + os.sep):
            shutil.rmtree(workspace, ignore_errors=True)
        raise HTTPException(500, f"Could not initialize project workspace: {exc}")


def resolve_owned_project(
    project_id: int,
    user: dict,
    *,
    ensure_workspace: bool = True,
) -> dict:
    """Return an owned project; admins may resolve any project."""
    db = get_db()
    row = db.execute(
        "SELECT * FROM dv_projects WHERE id=?", (int(project_id),)
    ).fetchone()
    db.close()
    if not row:
        raise HTTPException(404, "Project not found")
    project = dict(row)
    if (
        user.get("role") != "admin"
        and int(project.get("user_id") or 0) != int(user["user_id"])
    ):
        raise HTTPException(403, "Project belongs to another user")
    if ensure_workspace and not project.get("workspace_path"):
        owner_id = int(project.get("user_id") or user["user_id"])
        slug, workspace, preview_url = _initialize_project_workspace(
            owner_id, int(project["id"]), project["name"]
        )
        db = get_db()
        db.execute(
            """
            UPDATE dv_projects
            SET slug=?, workspace_path=?, preview_url=?,
                url=CASE WHEN url='' THEN ? ELSE url END,
                updated_at=datetime('now')
            WHERE id=?
            """,
            (slug, workspace, preview_url, preview_url, project["id"]),
        )
        db.commit()
        project = dict(
            db.execute(
                "SELECT * FROM dv_projects WHERE id=?", (project["id"],)
            ).fetchone()
        )
        db.close()
    workspace = os.path.realpath(project.get("workspace_path") or "")
    if ensure_workspace and (
        not workspace.startswith(PROJECT_WORKSPACE_ROOT + os.sep)
        or not os.path.isdir(workspace)
    ):
        raise HTTPException(500, "Project workspace is missing or outside its root")
    if ensure_workspace:
        os.chmod(os.path.dirname(workspace), 0o755)
        os.chmod(workspace, 0o755)
    return project

# ── Schema ────────────────────────────────────────────────────────────────────

def init_db_api_tables():
    """Create tables for the /db/* API. Safe to call multiple times."""
    db = get_db()
    db.executescript("""
    CREATE TABLE IF NOT EXISTS dv_sessions (
        id TEXT PRIMARY KEY,
        user_id INTEGER,
        ip TEXT,
        user_agent TEXT,
        last_heartbeat TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS dv_analytics_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        session_id TEXT,
        event_type TEXT NOT NULL,
        event_data TEXT DEFAULT '{}',
        ts TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS dv_users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        email TEXT DEFAULT '',
        display_name TEXT DEFAULT '',
        role TEXT DEFAULT 'user',
        last_login TEXT,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS dv_chat (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        session_id TEXT,
        role TEXT NOT NULL,
        content TEXT NOT NULL,
        agent TEXT DEFAULT '',
        model TEXT DEFAULT '',
        ts TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS dv_projects (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        name TEXT NOT NULL,
        url TEXT DEFAULT '',
        category TEXT DEFAULT '',
        status TEXT DEFAULT 'active',
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS dv_game_players (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        player_name TEXT UNIQUE NOT NULL,
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE TABLE IF NOT EXISTS dv_game_hiscores (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        player_id INTEGER NOT NULL,
        player_name TEXT NOT NULL,
        score INTEGER NOT NULL DEFAULT 0,
        map_id TEXT DEFAULT '',
        map_name TEXT DEFAULT '',
        difficulty TEXT DEFAULT 'normal',
        waves_survived INTEGER DEFAULT 0,
        stars INTEGER DEFAULT 0,
        play_mode TEXT DEFAULT 'classic',
        time_seconds INTEGER DEFAULT 0,
        ts TEXT NOT NULL DEFAULT (datetime('now')),
        FOREIGN KEY (player_id) REFERENCES dv_game_players(id)
    );
    CREATE TABLE IF NOT EXISTS dv_game_progress (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        player_id INTEGER NOT NULL,
        map_id TEXT NOT NULL,
        stars INTEGER DEFAULT 0,
        best_score INTEGER DEFAULT 0,
        best_wave INTEGER DEFAULT 0,
        completed INTEGER DEFAULT 0,
        updated_at TEXT NOT NULL DEFAULT (datetime('now')),
        UNIQUE(player_id, map_id),
        FOREIGN KEY (player_id) REFERENCES dv_game_players(id)
    );
    CREATE INDEX IF NOT EXISTS idx_dv_sess_hb ON dv_sessions(last_heartbeat DESC);
    CREATE INDEX IF NOT EXISTS idx_dv_ana_ts  ON dv_analytics_events(ts DESC);
    CREATE INDEX IF NOT EXISTS idx_dv_chat_ts ON dv_chat(ts DESC);
    CREATE INDEX IF NOT EXISTS idx_dv_hs_score ON dv_game_hiscores(score DESC);
    """)
    project_columns = {
        row["name"] for row in db.execute("PRAGMA table_info(dv_projects)").fetchall()
    }
    for column, ddl in (
        ("slug", "TEXT DEFAULT ''"),
        ("workspace_path", "TEXT DEFAULT ''"),
        ("preview_url", "TEXT DEFAULT ''"),
        ("updated_at", "TEXT DEFAULT ''"),
    ):
        if column not in project_columns:
            db.execute(f"ALTER TABLE dv_projects ADD COLUMN {column} {ddl}")
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_dv_projects_owner ON dv_projects(user_id, created_at DESC)"
    )
    db.commit()
    db.close()


# ── Session Heartbeat ─────────────────────────────────────────────────────────

@router.post("/session/heartbeat")
async def session_heartbeat(body: dict, request: Request):
    sid = body.get("session_id", "")
    uid = body.get("user_id")
    if not sid:
        raise HTTPException(400, "session_id required")
    ip = request.client.host if request.client else ""
    ua = request.headers.get("user-agent", "")[:200]
    now = datetime.now().isoformat()
    db = get_db()
    existing = db.execute("SELECT id FROM dv_sessions WHERE id=?", (sid,)).fetchone()
    if existing:
        db.execute("UPDATE dv_sessions SET last_heartbeat=?, user_id=? WHERE id=?",
                   (now, uid, sid))
    else:
        db.execute("INSERT INTO dv_sessions (id, user_id, ip, user_agent, last_heartbeat) VALUES (?,?,?,?,?)",
                   (sid, uid, ip, ua, now))
    db.commit()
    db.close()
    return {"ok": True}


# ── Analytics Events ──────────────────────────────────────────────────────────

@router.post("/analytics")
async def track_event(body: dict):
    uid = body.get("user_id")
    sid = body.get("session_id", "")
    event_type = body.get("event_type", "unknown")
    event_data = json.dumps(body.get("event_data", {}))
    db = get_db()
    db.execute("INSERT INTO dv_analytics_events (user_id, session_id, event_type, event_data) VALUES (?,?,?,?)",
               (uid, sid, event_type, event_data))
    db.commit()
    db.close()
    return {"ok": True}


# ── Users ─────────────────────────────────────────────────────────────────────

@router.get("/users/{username}")
async def get_user(
    username: str,
    user: dict = Depends(require_authenticated_user),
):
    db = get_db()
    if user.get("role") == "admin":
        row = db.execute(
            "SELECT * FROM dv_users WHERE username=?", (username,)
        ).fetchone()
    else:
        row = db.execute(
            "SELECT * FROM dv_users WHERE email=?", (user.get("email", ""),)
        ).fetchone()
    db.close()
    if not row:
        return None
    return dict(row)

@router.post("/users/{username}/login")
async def user_login_touch(
    username: str,
    user: dict = Depends(require_authenticated_user),
):
    db = get_db()
    if user.get("role") == "admin":
        db.execute(
            "UPDATE dv_users SET last_login=datetime('now') WHERE username=?",
            (username,),
        )
    else:
        db.execute(
            "UPDATE dv_users SET last_login=datetime('now') WHERE email=?",
            (user.get("email", ""),),
        )
    db.commit()
    db.close()
    return {"ok": True}

@router.post("/users")
async def create_user(
    body: dict,
    user: dict = Depends(require_authenticated_user),
):
    if user.get("role") == "admin":
        username = body.get("username", "").strip()
    else:
        username = f"auth-{user['user_id']}"
    email = user.get("email", "")
    display_name = user.get("display_name") or body.get("display_name") or username
    role = user.get("role", "user")
    if not username:
        raise HTTPException(400, "username required")
    db = get_db()
    try:
        db.execute("INSERT INTO dv_users (username, email, display_name, role) VALUES (?,?,?,?)",
                   (username, email, display_name, role))
        db.commit()
        uid = db.execute("SELECT id FROM dv_users WHERE username=?", (username,)).fetchone()["id"]
    except Exception:
        # Already exists — return existing
        row = db.execute("SELECT * FROM dv_users WHERE username=?", (username,)).fetchone()
        db.close()
        return dict(row) if row else {"error": "Failed to create user"}
    db.close()
    return {"id": uid, "username": username, "email": email, "display_name": display_name, "role": role}

@router.get("/users")
async def list_users(_admin: dict = Depends(require_admin_user)):
    db = get_db()
    rows = db.execute("SELECT id, username, email, display_name, role, last_login, created_at FROM dv_users ORDER BY id").fetchall()
    db.close()
    return [dict(r) for r in rows]

@router.patch("/users/{user_id}")
async def update_user(
    user_id: int,
    body: dict,
    user: dict = Depends(require_authenticated_user),
):
    db = get_db()
    target = db.execute(
        "SELECT id, email FROM dv_users WHERE id=?", (user_id,)
    ).fetchone()
    if not target:
        db.close()
        raise HTTPException(404, "User profile not found")
    is_admin = user.get("role") == "admin"
    if not is_admin and target["email"] != user.get("email", ""):
        db.close()
        raise HTTPException(403, "Cannot update another user's profile")
    sets = []
    vals = []
    allowed_fields = ("display_name", "email") if is_admin else ("display_name",)
    for k in allowed_fields:
        if k in body:
            sets.append(f"{k}=?")
            vals.append(body[k])
    if not sets:
        db.close()
        return {"ok": True}
    vals.append(user_id)
    db.execute(f"UPDATE dv_users SET {','.join(sets)} WHERE id=?", vals)
    db.commit()
    db.close()
    return {"ok": True}


# ── Chat Messages ─────────────────────────────────────────────────────────────

@router.post("/chat")
async def save_chat(
    body: dict,
    user: dict = Depends(require_authenticated_user),
):
    uid = user["user_id"]
    sid = body.get("session_id", "")
    role = body.get("role", "user")
    content = body.get("content", "")
    agent = body.get("agent", "")
    model = body.get("model", "")
    db = get_db()
    db.execute("INSERT INTO dv_chat (user_id, session_id, role, content, agent, model) VALUES (?,?,?,?,?,?)",
               (uid, sid, role, content[:10000], agent, model))
    db.commit()
    db.close()
    return {"ok": True}

@router.get("/chat/fallback")
async def chat_fallback(
    user: dict = Depends(require_authenticated_user),
):
    db = get_db()
    if user.get("role") == "admin":
        rows = db.execute(
            "SELECT * FROM dv_chat ORDER BY ts DESC LIMIT 50"
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT * FROM dv_chat WHERE user_id=? ORDER BY ts DESC LIMIT 50",
            (user["user_id"],),
        ).fetchall()
    db.close()
    return [dict(r) for r in rows]

@router.post("/chat/fallback")
async def chat_fallback_post(
    body: dict,
    user: dict = Depends(require_authenticated_user),
):
    return await save_chat(body, user)


# ── Projects ──────────────────────────────────────────────────────────────────

@router.post("/projects")
async def save_project(body: dict, user: dict = Depends(require_authenticated_user)):
    name = body.get("name", "")
    url = body.get("url", "")
    category = body.get("category", "")
    status = body.get("status", "active")
    project = create_project_record(user, name, url, category or "web", status)
    return _project_public(
        project,
        include_workspace=user.get("role") == "admin",
    )

@router.get("/projects")
async def list_projects(user: dict = Depends(require_authenticated_user)):
    db = get_db()
    if user.get("role") == "admin":
        rows = db.execute(
            "SELECT * FROM dv_projects ORDER BY created_at DESC"
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT * FROM dv_projects WHERE user_id=? ORDER BY created_at DESC",
            (user["user_id"],),
        ).fetchall()
    db.close()
    return [
        _project_public(
            dict(row),
            include_workspace=user.get("role") == "admin",
        )
        for row in rows
    ]


@router.post("/projects/{project_id}/activate")
async def activate_project(
    project_id: int,
    user: dict = Depends(require_authenticated_user),
):
    """Provision legacy rows lazily and return the project's runtime metadata."""
    project = resolve_owned_project(project_id, user, ensure_workspace=True)
    return _project_public(
        project,
        include_workspace=user.get("role") == "admin",
    )


_PROJECT_FILE_MAX_BYTES = 1024 * 1024
_PROJECT_TREE_MAX_ITEMS = 1200
_PROJECT_FILE_SKIP = {
    ".git", "node_modules", ".next", "dist", "build",
    "__pycache__", ".venv", "venv",
}
_PROJECT_FILE_BLOCKED = {".git", "node_modules", ".env", ".env.local"}


def _resolve_project_file(project: dict, relative_path: str = "") -> str:
    workspace = os.path.realpath(project["workspace_path"])
    rel = str(relative_path or "").replace("\\", "/").strip("/")
    parts = [part for part in rel.split("/") if part]
    if any(part in {"", ".", ".."} for part in parts):
        raise HTTPException(400, "Invalid project-relative path")
    if any(part.lower() in _PROJECT_FILE_BLOCKED for part in parts):
        raise HTTPException(403, "That project path is protected")
    target = os.path.realpath(os.path.join(workspace, *parts))
    if target != workspace and not target.startswith(workspace + os.sep):
        raise HTTPException(400, "Path escapes project workspace")
    return target


def _commit_project_change(workspace: str, relative_paths: list[str], message: str):
    safe_paths = [path for path in relative_paths if path]
    if not safe_paths:
        return
    subprocess.run(
        ["git", "add", "-A", "--", *safe_paths],
        cwd=workspace,
        capture_output=True,
        text=True,
        timeout=20,
    )
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=DaveAI",
            "-c",
            "user.email=agent@daveai.tech",
            "commit",
            "-m",
            message[:72],
        ],
        cwd=workspace,
        capture_output=True,
        text=True,
        timeout=30,
    )


@router.get("/projects/{project_id}/files")
async def project_files(
    project_id: int,
    path: str = "",
    depth: int = 6,
    user: dict = Depends(require_authenticated_user),
):
    project = resolve_owned_project(project_id, user, ensure_workspace=True)
    workspace = os.path.realpath(project["workspace_path"])
    start = _resolve_project_file(project, path)
    if not os.path.isdir(start):
        raise HTTPException(404, "Project folder not found")
    depth = max(1, min(int(depth or 6), 10))
    items = []
    for root, dirs, files in os.walk(start):
        dirs[:] = sorted(d for d in dirs if d not in _PROJECT_FILE_SKIP)
        rel_root = os.path.relpath(root, workspace)
        level = 0 if rel_root == "." else len(rel_root.split(os.sep))
        if level >= depth:
            dirs.clear()
            continue
        for directory in dirs:
            rel = os.path.relpath(os.path.join(root, directory), workspace).replace("\\", "/")
            items.append({
                "type": "dir",
                "name": directory,
                "rel": rel,
                "depth": level,
            })
            if len(items) >= _PROJECT_TREE_MAX_ITEMS:
                break
        if len(items) >= _PROJECT_TREE_MAX_ITEMS:
            break
        for filename in sorted(files):
            target = os.path.join(root, filename)
            rel = os.path.relpath(target, workspace).replace("\\", "/")
            items.append({
                "type": "file",
                "name": filename,
                "rel": rel,
                "depth": level,
                "size": os.path.getsize(target),
            })
            if len(items) >= _PROJECT_TREE_MAX_ITEMS:
                break
        if len(items) >= _PROJECT_TREE_MAX_ITEMS:
            break
    return {
        "ok": True,
        "project_id": project["id"],
        "project_name": project["name"],
        "root": project["name"],
        "preview_url": project.get("preview_url") or project.get("url") or "",
        "items": items,
        "truncated": len(items) >= _PROJECT_TREE_MAX_ITEMS,
    }


@router.get("/projects/{project_id}/file")
async def project_file_read(
    project_id: int,
    path: str,
    user: dict = Depends(require_authenticated_user),
):
    project = resolve_owned_project(project_id, user, ensure_workspace=True)
    target = _resolve_project_file(project, path)
    if not os.path.isfile(target):
        raise HTTPException(404, "Project file not found")
    size = os.path.getsize(target)
    if size > _PROJECT_FILE_MAX_BYTES:
        raise HTTPException(413, "Project file is too large for the editor")
    try:
        with open(target, encoding="utf-8") as handle:
            content = handle.read()
    except UnicodeDecodeError:
        raise HTTPException(415, "Binary files cannot be opened in the text editor")
    return {"ok": True, "path": path, "size": size, "content": content}


@router.put("/projects/{project_id}/file")
async def project_file_write(
    project_id: int,
    body: dict,
    user: dict = Depends(require_authenticated_user),
):
    project = resolve_owned_project(project_id, user, ensure_workspace=True)
    relative = str(body.get("path") or "").replace("\\", "/").strip("/")
    content = body.get("content")
    if not relative:
        raise HTTPException(400, "path required")
    if not isinstance(content, str):
        raise HTTPException(400, "content must be text")
    if len(content.encode("utf-8")) > _PROJECT_FILE_MAX_BYTES:
        raise HTTPException(413, "Project file exceeds the 1 MB editor limit")
    target = _resolve_project_file(project, relative)
    os.makedirs(os.path.dirname(target), mode=0o755, exist_ok=True)
    os.chmod(os.path.dirname(target), 0o755)
    temp = f"{target}.daveai-{uuid.uuid4().hex[:8]}.tmp"
    try:
        with open(temp, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
        os.replace(temp, target)
    finally:
        if os.path.exists(temp):
            os.remove(temp)
    _commit_project_change(
        project["workspace_path"],
        [relative],
        f"files: save {relative}",
    )
    db = get_db()
    db.execute(
        "UPDATE dv_projects SET updated_at=datetime('now') WHERE id=?",
        (project_id,),
    )
    db.commit()
    db.close()
    return {
        "ok": True,
        "path": relative,
        "size": len(content.encode("utf-8")),
        "preview_url": project.get("preview_url") or project.get("url") or "",
    }


@router.post("/projects/{project_id}/folders")
async def project_folder_create(
    project_id: int,
    body: dict,
    user: dict = Depends(require_authenticated_user),
):
    project = resolve_owned_project(project_id, user, ensure_workspace=True)
    relative = str(body.get("path") or "").replace("\\", "/").strip("/")
    if not relative:
        raise HTTPException(400, "path required")
    target = _resolve_project_file(project, relative)
    os.makedirs(target, mode=0o755, exist_ok=True)
    os.chmod(target, 0o755)
    keep = os.path.join(target, ".gitkeep")
    if not os.path.exists(keep):
        with open(keep, "w", encoding="utf-8"):
            pass
    keep_rel = os.path.relpath(keep, project["workspace_path"]).replace("\\", "/")
    _commit_project_change(
        project["workspace_path"],
        [keep_rel],
        f"files: create folder {relative}",
    )
    return {"ok": True, "path": relative}


@router.patch("/projects/{project_id}/file")
async def project_file_rename(
    project_id: int,
    body: dict,
    user: dict = Depends(require_authenticated_user),
):
    project = resolve_owned_project(project_id, user, ensure_workspace=True)
    source_rel = str(body.get("from") or "").replace("\\", "/").strip("/")
    target_rel = str(body.get("to") or "").replace("\\", "/").strip("/")
    if not source_rel or not target_rel:
        raise HTTPException(400, "from and to are required")
    source = _resolve_project_file(project, source_rel)
    target = _resolve_project_file(project, target_rel)
    if not os.path.exists(source):
        raise HTTPException(404, "Source path not found")
    if os.path.exists(target):
        raise HTTPException(409, "Target path already exists")
    os.makedirs(os.path.dirname(target), mode=0o755, exist_ok=True)
    os.chmod(os.path.dirname(target), 0o755)
    shutil.move(source, target)
    _commit_project_change(
        project["workspace_path"],
        [source_rel, target_rel],
        f"files: rename {source_rel} to {target_rel}",
    )
    return {"ok": True, "from": source_rel, "to": target_rel}


@router.delete("/projects/{project_id}")
async def delete_project(
    project_id: int,
    user: dict = Depends(require_authenticated_user),
):
    """Delete a saved project owned by the caller; admins may delete any row."""
    db = get_db()
    row = db.execute(
        "SELECT id, user_id, name FROM dv_projects WHERE id=?",
        (project_id,),
    ).fetchone()
    if not row:
        db.close()
        raise HTTPException(404, "Project not found")
    if user.get("role") != "admin" and row["user_id"] != user["user_id"]:
        db.close()
        raise HTTPException(403, "Project belongs to another user")
    db.execute("DELETE FROM dv_projects WHERE id=?", (project_id,))
    db.commit()
    db.close()
    log_event(
        "project_delete",
        f"id={project_id} owner={row['user_id']} actor={user['user_id']}",
    )
    return {
        "ok": True,
        "id": project_id,
        "name": row["name"],
        "workspace_retained": True,
    }


# ── Game Players ──────────────────────────────────────────────────────────────

@router.get("/game/players/{player_name}")
async def get_player(player_name: str):
    db = get_db()
    row = db.execute("SELECT * FROM dv_game_players WHERE player_name=?", (player_name,)).fetchone()
    db.close()
    if not row:
        return None
    return dict(row)

@router.post("/game/players")
async def create_player(body: dict):
    uid = body.get("user_id")
    name = body.get("player_name", "").strip()
    if not name:
        raise HTTPException(400, "player_name required")
    db = get_db()
    try:
        db.execute("INSERT INTO dv_game_players (user_id, player_name) VALUES (?,?)", (uid, name))
        db.commit()
        pid = db.execute("SELECT id FROM dv_game_players WHERE player_name=?", (name,)).fetchone()["id"]
    except Exception:
        row = db.execute("SELECT * FROM dv_game_players WHERE player_name=?", (name,)).fetchone()
        db.close()
        return dict(row) if row else {"error": "Failed to create player"}
    db.close()
    return {"id": pid, "player_name": name, "user_id": uid}


# ── Game Hi-Scores ────────────────────────────────────────────────────────────

@router.get("/game/hiscores")
async def get_hiscores(limit: int = 20, map_id: str = ""):
    db = get_db()
    if map_id:
        rows = db.execute(
            "SELECT * FROM dv_game_hiscores WHERE map_id=? ORDER BY score DESC LIMIT ?",
            (map_id, limit)).fetchall()
    else:
        rows = db.execute(
            "SELECT * FROM dv_game_hiscores ORDER BY score DESC LIMIT ?",
            (limit,)).fetchall()
    db.close()
    return [dict(r) for r in rows]

@router.post("/game/hiscores")
async def save_hiscore(body: dict):
    pid = body.get("player_id")
    pname = body.get("player_name", "")
    score = body.get("score", 0)
    map_id = body.get("map_id", "")
    map_name = body.get("map_name", "")
    diff = body.get("difficulty", "normal")
    waves = body.get("waves_survived", 0)
    stars = body.get("stars", 0)
    mode = body.get("play_mode", "classic")
    time_s = body.get("time_seconds", 0)
    if not pid:
        raise HTTPException(400, "player_id required")
    db = get_db()
    db.execute(
        "INSERT INTO dv_game_hiscores (player_id, player_name, score, map_id, map_name, difficulty, waves_survived, stars, play_mode, time_seconds) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (pid, pname, score, map_id, map_name, diff, waves, stars, mode, time_s))
    db.commit()
    hid = db.execute("SELECT last_insert_rowid()").fetchone()[0]
    db.close()
    log_event("game_hiscore", f"{pname} score={score} map={map_id}")
    return {"id": hid, "score": score, "player_name": pname}


# ── Game Progress ─────────────────────────────────────────────────────────────

@router.post("/game/progress")
async def save_progress(body: dict):
    pid = body.get("player_id")
    map_id = body.get("map_id", "")
    stars = body.get("stars", 0)
    best_score = body.get("best_score", 0)
    best_wave = body.get("best_wave", 0)
    completed = 1 if body.get("completed") else 0
    if not pid or not map_id:
        raise HTTPException(400, "player_id and map_id required")
    db = get_db()
    existing = db.execute(
        "SELECT id, stars, best_score, best_wave FROM dv_game_progress WHERE player_id=? AND map_id=?",
        (pid, map_id)).fetchone()
    if existing:
        new_stars = max(existing["stars"], stars)
        new_score = max(existing["best_score"], best_score)
        new_wave = max(existing["best_wave"], best_wave)
        db.execute(
            "UPDATE dv_game_progress SET stars=?, best_score=?, best_wave=?, completed=?, updated_at=datetime('now') WHERE player_id=? AND map_id=?",
            (new_stars, new_score, new_wave, completed, pid, map_id))
    else:
        db.execute(
            "INSERT INTO dv_game_progress (player_id, map_id, stars, best_score, best_wave, completed) VALUES (?,?,?,?,?,?)",
            (pid, map_id, stars, best_score, best_wave, completed))
    db.commit()
    db.close()
    return {"ok": True}

@router.get("/game/progress/{player_id}")
async def get_progress(player_id: int):
    db = get_db()
    rows = db.execute("SELECT * FROM dv_game_progress WHERE player_id=? ORDER BY map_id", (player_id,)).fetchall()
    db.close()
    return [dict(r) for r in rows]


# ── Dashboard Stats ───────────────────────────────────────────────────────────

@router.get("/dashboard")
async def dashboard(_user: dict = Depends(require_authenticated_user)):
    db = get_db()
    user_count = db.execute("SELECT COUNT(*) as c FROM dv_users").fetchone()["c"]
    chat_count = db.execute("SELECT COUNT(*) as c FROM dv_chat").fetchone()["c"]
    project_count = db.execute("SELECT COUNT(*) as c FROM dv_projects").fetchone()["c"]
    hiscore_count = db.execute("SELECT COUNT(*) as c FROM dv_game_hiscores").fetchone()["c"]
    analytics_count = db.execute("SELECT COUNT(*) as c FROM dv_analytics_events").fetchone()["c"]
    player_count = db.execute("SELECT COUNT(*) as c FROM dv_game_players").fetchone()["c"]
    # Active sessions in last 5 minutes
    active = db.execute(
        "SELECT COUNT(*) as c FROM dv_sessions WHERE last_heartbeat > datetime('now', '-5 minutes')").fetchone()["c"]
    # Recent analytics
    recent_events = db.execute(
        "SELECT event_type, COUNT(*) as c FROM dv_analytics_events WHERE ts > datetime('now', '-1 hour') GROUP BY event_type ORDER BY c DESC LIMIT 10").fetchall()
    db.close()
    return {
        "users": user_count, "chat_messages": chat_count, "projects": project_count,
        "hiscores": hiscore_count, "analytics_events": analytics_count,
        "game_players": player_count, "active_sessions": active,
        "recent_events": [dict(r) for r in recent_events],
    }


# ── VPS Stats ─────────────────────────────────────────────────────────────────

@router.get("/vps-stats")
async def vps_stats(_admin: dict = Depends(require_admin_user)):
    """Return VPS resource stats in the nested structure the UI expects."""
    stats = {
        "cpu": {"percent": 0, "cores": 0},
        "memory": {"percent": 0, "used": 0, "total": 0},
        "disk": {"percent": 0, "used": 0, "total": 0},
        "os": "Linux", "kernel": "", "uptime": "unknown",
        "load": {"1m": "0", "5m": "0", "15m": "0"},
        "postgresql": "unknown", "services": []
    }
    def _run(cmd):
        try:
            r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=5)
            return r.stdout.strip() if r.returncode == 0 else ""
        except Exception:
            return ""

    # OS info
    stats["os"] = _run("lsb_release -ds 2>/dev/null || cat /etc/os-release 2>/dev/null | head -1") or "Linux"
    stats["kernel"] = _run("uname -r")
    stats["uptime"] = _run("uptime -p") or "unknown"

    # Load average
    load_str = _run("cat /proc/loadavg 2>/dev/null")
    if load_str:
        parts = load_str.split()
        if len(parts) >= 3:
            stats["load"] = {"1m": parts[0], "5m": parts[1], "15m": parts[2]}

    # CPU
    cores = _run("nproc 2>/dev/null")
    stats["cpu"]["cores"] = int(cores) if cores.isdigit() else 0
    # CPU percent — robust parse (mpstat format varies; can emit concatenated multi-core values)
    cpu_pct_raw = _run("mpstat 1 1 2>/dev/null | tail -1 | awk '{print 100-$NF}'") or "0"
    try:
        import re as _re_cpu
        _m = _re_cpu.match(r'\s*(\d+(?:\.\d+)?)', cpu_pct_raw)
        stats["cpu"]["percent"] = float(_m.group(1)) if _m else 0
    except (ValueError, TypeError):
        stats["cpu"]["percent"] = 0

    # Memory (bytes for UI _fmtBytes)
    mem_str = _run("free -b | awk 'NR==2{printf \"%d %d\", $3, $2}'")
    if mem_str:
        parts = mem_str.split()
        if len(parts) == 2:
            used, total = int(parts[0]), int(parts[1])
            stats["memory"] = {
                "percent": round(100 * used / total, 1) if total else 0,
                "used": used, "total": total
            }

    # Disk (bytes for UI _fmtBytes)
    disk_str = _run("df -B1 / | awk 'NR==2{printf \"%d %d %s\", $3, $2, $5}'")
    if disk_str:
        parts = disk_str.split()
        if len(parts) >= 3:
            used, total = int(parts[0]), int(parts[1])
            pct_str = parts[2].replace("%", "")
            stats["disk"] = {
                "percent": float(pct_str) if pct_str else 0,
                "used": used, "total": total
            }

    # PostgreSQL status
    pg = _run("systemctl is-active postgresql 2>/dev/null")
    stats["postgresql"] = pg if pg else "unknown"

    # PM2 services
    pm2_json = _run("pm2 jlist 2>/dev/null")
    if pm2_json:
        try:
            import json as _json
            svcs = _json.loads(pm2_json)
            stats["services"] = [
                {"name": s.get("name", "?"), "status": s.get("pm2_env", {}).get("status", "?"),
                 "cpu": s.get("monit", {}).get("cpu", 0),
                 "memory": s.get("monit", {}).get("memory", 0),
                 "memory_mb": round(s.get("monit", {}).get("memory", 0) / 1048576, 1),
                 "uptime": s.get("pm2_env", {}).get("pm_uptime", 0),
                 "uptime_ms": s.get("pm2_env", {}).get("pm_uptime", 0),
                 "restarts": s.get("pm2_env", {}).get("restart_time", 0)}
                for s in svcs
            ]
        except Exception:
            pass

    return stats


# ── Active Sessions ───────────────────────────────────────────────────────────

@router.get("/sessions/active")
async def active_sessions(_admin: dict = Depends(require_admin_user)):
    db = get_db()
    rows = db.execute(
        "SELECT * FROM dv_sessions WHERE last_heartbeat > datetime('now', '-5 minutes') ORDER BY last_heartbeat DESC"
    ).fetchall()
    db.close()
    return [dict(r) for r in rows]


# ── Logs ──────────────────────────────────────────────────────────────────────

@router.get("/logs/{service}")
async def get_logs(
    service: str,
    _admin: dict = Depends(require_admin_user),
):
    """Get recent PM2 logs for a service."""
    allowed = {"agent-brain", "litellm", "edge-tts", "agentic-ui", "watchdog", "self-improve"}
    if service not in allowed:
        raise HTTPException(400, f"Unknown service: {service}")
    try:
        r = subprocess.run(
            f"pm2 logs {service} --nostream --lines 50 2>&1",
            shell=True, capture_output=True, text=True, timeout=10)
        lines = r.stdout.strip().splitlines()[-50:]
        return {"service": service, "entries": lines}
    except Exception as e:
        return {"service": service, "entries": [], "error": str(e)}


# ── Raw Query (admin only — guarded at route level) ──────────────────────────

@router.post("/query")
async def raw_query(
    body: dict,
    _admin: dict = Depends(require_admin_user),
):
    sql = body.get("sql", "").strip()
    if not sql:
        raise HTTPException(400, "sql required")
    # Safety: only allow SELECT
    if not sql.upper().startswith("SELECT"):
        raise HTTPException(403, "Only SELECT queries allowed")
    db = get_db()
    try:
        rows = db.execute(sql).fetchall()
        db.close()
        return {"rows": [dict(r) for r in rows], "count": len(rows)}
    except Exception as e:
        db.close()
        return {"error": str(e), "rows": [], "count": 0}


# ── Tier-1 chat memory helpers (added 2026-05-24) ────────────────────────────
# Used by brain_api.py /stream handler to give DaveAI per-session conversation
# memory. NO new HTTP routes — these are direct Python imports.
# Design spec: docs/audit-2026-05-24/wave2-handoffs/09-PER-SESSION-MEMORY-IMPL.md

def chat_save_turn(session_id: str, user_id, role: str,
                   content: str, agent: str = "", model: str = "") -> None:
    """Persist one chat turn to dv_chat. Best-effort — swallows DB errors so a
    save failure never breaks the user-facing reply.

    role: 'user' or 'ai' (matches existing dv_chat convention).
    user_id: int|None — None for anonymous traffic.

    Side-effect (Wave 4C, 2026-05-25): also fires a background semantic
    embedding into memory.semantic_chunks (pgvector) so the message becomes
    cross-session-recallable in future conversations. Strictly fire-and-forget
    — embedding failures must never affect the user-facing reply path.
    """
    dv_chat_id = None
    try:
        db = get_db()
        cur = db.execute(
            "INSERT INTO dv_chat (user_id, session_id, role, content, agent, model) "
            "VALUES (?,?,?,?,?,?)",
            (user_id, session_id, role, (content or "")[:10000], agent, model)
        )
        try:
            dv_chat_id = cur.lastrowid
        except Exception:
            dv_chat_id = None
        db.commit()
        db.close()
    except Exception as e:
        try:
            log_event("dv_chat_save_fail", f"sid={(session_id or '')[:8]} err={type(e).__name__}")
        except Exception:
            pass
        return  # DB write failed — skip semantic indexing entirely.

    # ── Wave 4C: fire-and-forget semantic indexing ──────────────────────────
    # Cross-session recall (Tier-2 memory). Goes in a background thread so the
    # /stream reply path stays sub-millisecond from here. Any failure inside
    # the helper is swallowed by save_chunk_async / save_chunk.
    try:
        text = (content or "").strip()
        if session_id and text and len(text) >= 8:
            from brain_memory_semantic import save_chunk_async
            save_chunk_async(
                session_id=session_id,
                source_kind="chat",
                source_ref=str(dv_chat_id) if dv_chat_id else None,
                text=text[:8000],
                owner_user_id=(str(user_id) if user_id is not None else None),
                meta={"role": role, "agent": agent, "model": model},
            )
    except Exception as _sem_err:
        try:
            log_event(
                "semantic_index_skip",
                f"sid={(session_id or '')[:8]} err={type(_sem_err).__name__}",
            )
        except Exception:
            pass


def chat_load_history(session_id: str, limit: int = 30,
                      max_chars: int = 320_000,
                      current_user_msg: str = "") -> list:
    """Load the last `limit` turns for this session, return chronological list
    of {role, content} dicts ready to splice into an LLM `messages` array.

    Token-budget guard: rough estimate = total chars / 4. If estimated tokens
    exceed (max_chars/4) -> approx 80K tokens, the OLDEST turns are dropped
    first (most-recent context wins).

    Wave 4C augmentation (2026-05-25): if the most recent USER turn looks
    substantive, prepend a single 'system' note carrying the top-K cross-
    session semantic recall hits. This is what makes DaveAI remember context
    from past sessions, not just the current one. Recall failure is silent —
    falls back to pure in-session history.
    """
    if not session_id:
        return []
    try:
        db = get_db()
        rows = db.execute(
            "SELECT role, content FROM dv_chat WHERE session_id=? "
            "ORDER BY ts DESC LIMIT ?",
            (session_id, max(1, min(int(limit), 100)))
        ).fetchall()
        db.close()
    except Exception:
        return []

    # Reverse to chronological order (oldest -> newest)
    history = [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]

    # Trim by char budget -- drop oldest first
    total = sum(len(m["content"]) for m in history)
    while history and total > max_chars:
        dropped = history.pop(0)
        total -= len(dropped["content"])

    # ── Wave 4C: cross-session semantic recall preamble ──────────────────────
    # Query strategy: recall once PER recent user message and de-dup the
    # union. Brain_api.py /stream calls chat_load_history BEFORE
    # chat_save_turn(user), so the CURRENT user message is not yet in
    # `history`. Multi-query recall on the last 1–3 user turns gives us
    # broader topical coverage than a single joint query, which can be
    # biased by the dominant topic (e.g. asking "what colour do I prefer?"
    # after dog talk shouldn't return dog facts — recalling on each msg
    # independently and ranking by similarity avoids that bias).
    #
    # Token budget: preamble capped at ~1500 chars (well under 20% of
    # max_chars default 320 000 char ≈ 80K-token budget).
    try:
        user_msgs: list[str] = []
        # Wave 4C turn-1 fix: include the CURRENT user message in recall queries
        # so a brand-new session's first question can still hit past-session facts.
        if current_user_msg:
            cur = current_user_msg.strip()
            if cur and len(cur) >= 4:
                user_msgs.append(cur)
        for m in reversed(history):
            if (m.get("role") or "").lower() == "user":
                txt = (m.get("content") or "").strip()
                if txt and len(txt) >= 4:
                    user_msgs.append(txt)
                    if len(user_msgs) >= 3:
                        break
        if user_msgs:
            from brain_memory_semantic import (
                recall as _semantic_recall,
                format_recall_as_system_note,
            )
            # Recall per user message (k=8 each → broader topical coverage so
            # facts from multiple themes can co-surface), merge by id keeping
            # the max similarity any single query achieved.
            merged: dict[str, dict] = {}
            for q in user_msgs:
                try:
                    hits = _semantic_recall(
                        query=q[:500],
                        k=4,  # Wave 1j latency tune: k=8 → k=4 cuts ~40ms p50; multi-query still 12+ chunks
                        exclude_session_id=session_id,
                        min_similarity=0.40,
                    )
                except Exception:
                    hits = []
                for h in hits:
                    cid = h.get("id")
                    if not cid:
                        continue
                    prev = merged.get(cid)
                    if prev is None or h["similarity"] > prev["similarity"]:
                        merged[cid] = h
            # Top 8 by similarity, descending.
            chunks = sorted(merged.values(),
                            key=lambda c: c["similarity"],
                            reverse=True)[:8]
            note = format_recall_as_system_note(chunks, max_chars=1500)
            if note:
                # Insert at the head of history so quick_reply lands it
                # at the top of the prior-conversation block. Use
                # role='system' so any future caller that respects
                # role-types treats it correctly. Today's quick_reply
                # will stringify it as "Assistant: <note>" — the note's
                # forceful "FACTS YOU KNOW" phrasing survives that.
                history.insert(0, {"role": "system", "content": note})
    except Exception as _rec_err:
        try:
            log_event(
                "semantic_recall_skip",
                f"sid={(session_id or '')[:8]} err={type(_rec_err).__name__}",
            )
        except Exception:
            pass

    return history
