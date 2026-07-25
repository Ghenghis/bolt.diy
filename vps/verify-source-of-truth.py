#!/usr/bin/env python3
"""Fail fast when DaveAI deploy sources drift from verified production truth."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parent
UI = ROOT / "daveai-ui-v6.html"
CSS = ROOT / "assets" / "daveai-v6.css"
RUNTIME_UI = (
    ROOT
    / "patches"
    / "agent-runtime-completion-20260724-src"
    / "daveai-ui-v6.html"
)
SITES = ROOT / "daveai-sites-config.json"
PROJECTS = ROOT / "daveai-project-catalog.json"
ASTEROIDS = ROOT / "games" / "asteroids"
CHECKERS_CROWNING = ROOT / "games" / "checkers-crowning"

EXPECTED_SOON: set[str] = set()
EXPECTED_AUTH = {
    "diy.daveai.tech",
    "dev.daveai.tech",
    "staging.daveai.tech",
    "git.daveai.tech",
    "db.daveai.tech",
    "monitor.daveai.tech",
    "fleet.daveai.tech",
    "game.daveai.tech",
}
EXPECTED_NEW_HOST_STATUS = {
    "diy.daveai.tech": "auth",
    "dev.daveai.tech": "auth",
    "staging.daveai.tech": "auth",
    "git.daveai.tech": "auth",
    "db.daveai.tech": "auth",
    "monitor.daveai.tech": "auth",
    "fleet.daveai.tech": "auth",
    "ws.daveai.tech": "live",
    "hermes3d.daveai.tech": "live",
}
EXPECTED_PROJECT_STATUS = {
    "srv-daveai-dev": "auth",
    "srv-daveai-staging": "auth",
    "srv-daveai-diy": "auth",
    "srv-hermes-webui": "auth",
    "srv-hermes": "auth",
    "srv-hermes3d": "live",
    "srv-fleet": "auth",
    "srv-auth": "live",
    "srv-bolt": "auth",
    "srv-hermestv": "live",
    "srv-tv": "live",
    "srv-studio": "live",
    "srv-web-pages": "live",
    "srv-windsurf": "auth",
    "srv-voice-landing": "live",
    "srv-games-portal": "auth",
    "srv-game-gangster-wars": "auth",
    "srv-streamhub": "live",
    "srv-apps-launcher": "auth",
    "srv-iptv-zero": "auth",
    "srv-xstream": "auth",
    "srv-smart-iptv": "auth",
    "srv-iptvnator": "auth",
    "srv-stalker": "auth",
    "srv-extreme-infinitv": "auth",
    "srv-nuvio": "auth",
    "srv-wizju": "auth",
    "srv-iptv-stream": "auth",
    "srv-iptv-restream": "auth",
    "srv-open-tv": "auth",
    "srv-ynotv": "auth",
    "srv-tvapp": "auth",
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"source-of-truth verification failed: {message}")


def main() -> None:
    asteroids_files = (
        ASTEROIDS / "index.html",
        ASTEROIDS / "styles.css",
        ASTEROIDS / "game.js",
    )
    checkers_files = (
        CHECKERS_CROWNING / "index.html",
        CHECKERS_CROWNING / "styles.css",
        CHECKERS_CROWNING / "game.js",
    )
    for path in (UI, CSS, RUNTIME_UI, SITES, PROJECTS, *asteroids_files, *checkers_files):
        require(path.is_file(), f"missing {path}")

    ui_hash = sha256(UI)
    css_hash = sha256(CSS)
    runtime_ui_hash = sha256(RUNTIME_UI)
    require(ui_hash == runtime_ui_hash, "top-level UI differs from runtime bundle")

    ui_text = UI.read_text(encoding="utf-8")
    css_text = CSS.read_text(encoding="utf-8")
    require(
        '/assets/daveai-v6.css?v=20260725-game-runtime-3' in ui_text,
        "UI does not reference the canonical responsive workspace stylesheet",
    )
    for selector in (
        'body[data-device-mode="tablet"] #bframe',
        'body.workspace-rp-hidden #rp-tb',
        'body[data-device-mode="tablet"].workspace-chat-expanded #chat',
        'body:is([data-device-mode="android"], [data-device-mode="mobile"]).workspace-chat-compact #chat',
    ):
        require(selector in css_text, f"responsive stylesheet contract missing: {selector}")
    for stale in ("Tools (113)", "Search 113 tools", "113 catalog / 116 runtime"):
        require(stale not in ui_text, f"stale UI count remains: {stale}")
    require(
        "document.body.setAttribute('data-mode', 'code')" not in ui_text,
        "canvas Code tab must not overwrite the selected global mode",
    )
    require(
        "document.body.setAttribute('data-mode', selectedMode)" in ui_text,
        "Preview must restore the selected global mode after leaving Code",
    )
    require(
        'aria-disabled="true" title="Admin role required"' in ui_text,
        "locked Admin mode must expose disabled semantics",
    )
    require(
        '#fp-sites .site-badge[style*="#b2bec3"]' in ui_text
        and "color:#FCD34D!important" in ui_text,
        "soon status badges must remain readable",
    )
    require(
        '#fp-sites .site-badge[style*="#7C3AED"]' in ui_text
        and "color:#EDE9FE!important" in ui_text,
        "auth status badge must remain readable",
    )
    require(
        ">soon</span>" not in ui_text,
        "static Sites panel still contains a soon label",
    )
    for domain, expected_status in EXPECTED_NEW_HOST_STATUS.items():
        require(
            f"'{domain}': '{expected_status}'" in ui_text,
            f"project hostname truth missing {domain}={expected_status}",
        )

    sites_doc = json.loads(SITES.read_text(encoding="utf-8"))
    sites = sites_doc.get("sites") or []
    require(len(sites) == 22, f"expected 22 sites, found {len(sites)}")
    by_domain = {site["domain"]: site for site in sites}
    require(len(by_domain) == 22, "duplicate site domains")
    counts = Counter(site.get("status") for site in sites)
    require(counts == Counter({"live": 14, "auth": 8}), f"bad site counts: {dict(counts)}")
    require(
        {domain for domain, site in by_domain.items() if site["status"] == "soon"}
        == EXPECTED_SOON,
        "soon-domain set drifted",
    )
    require(
        {domain for domain, site in by_domain.items() if site["status"] == "auth"}
        == EXPECTED_AUTH,
        "auth-domain set drifted",
    )
    require(
        by_domain["api.daveai.tech"]["url"] == "https://api.daveai.tech/health",
        "API site must target its health route",
    )
    require(
        by_domain["monitor.daveai.tech"]["port"] == 3030,
        "monitor site must target the non-conflicting Grafana port",
    )

    project_doc = json.loads(PROJECTS.read_text(encoding="utf-8"))
    status_definitions = project_doc.get("statusDefinitions") or {}
    require(
        {"live", "auth", "needs-proof", "historical", "partial-accepted"} <= set(status_definitions),
        "project status definitions are incomplete",
    )
    projects = project_doc.get("projects") or []
    require(len(projects) == 55, f"expected 55 catalog projects, found {len(projects)}")
    project_by_id = {project["id"]: project for project in projects}
    require(len(project_by_id) == 55, "duplicate project ids")
    project_counts = Counter(project.get("status") for project in projects)
    require(
        project_counts
        == Counter(
            {
                "live": 30,
                "auth": 24,
                "historical": 1,
            }
        ),
        f"bad project status counts: {dict(project_counts)}",
    )
    require(project_counts.get("needs-proof", 0) == 0, "no catalog entry may remain needs-proof")
    require(project_counts.get("partial-accepted", 0) == 0, "no catalog entry may remain partial-accepted")
    for project_id, expected_status in EXPECTED_PROJECT_STATUS.items():
        project = project_by_id.get(project_id, {})
        actual = project.get("status")
        require(
            actual == expected_status,
            f"{project_id} expected {expected_status}, found {actual}",
        )
        if expected_status == "auth":
            require(
                project.get("launchMode") == "external",
                f"{project_id} auth target must launch externally",
            )

    live_games = {
        project["id"]
        for project in projects
        if project.get("cat") == "games" and project.get("status") == "live"
    }
    require(
        live_games == {
            "srv-siege-td",
            "srv-td2",
            "srv-asteroids",
            "srv-arcade",
            "srv-arcade-snake",
            "srv-arcade-pacman",
            "srv-arcade-tetris",
            "srv-arcade-towerdefense",
            "srv-game-snake",
            "srv-game-pacman",
            "srv-game-tictactoe",
            "srv-game-tictactoe-ai",
            "srv-game-chess",
            "srv-game-checkers",
            "srv-game-breakout",
            "srv-game-memory",
            "srv-game-wheel-hangman",
            "srv-game-checkers-crowning",
        },
        f"unexpected live game set: {sorted(live_games)}",
    )
    require(
        all(project_by_id[project_id].get("embed") is True for project_id in live_games),
        "runtime-proven games must be same-origin embeddable",
    )

    print(
        json.dumps(
            {
                "status": "pass",
                "ui_sha256": ui_hash,
                "css_sha256": css_hash,
                "sites": dict(sorted(counts.items())),
                "projects": len(projects),
                "live_games": sorted(live_games),
                "asteroids_sha256": {
                    path.name: sha256(path) for path in asteroids_files
                },
                "checkers_crowning_sha256": {
                    path.name: sha256(path) for path in checkers_files
                },
                "critical_project_statuses": EXPECTED_PROJECT_STATUS,
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
