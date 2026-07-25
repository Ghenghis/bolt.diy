# DaveAI Deployment Source of Truth

The authoritative deployment inputs are:

- `daveai-ui-v6.html` for both the production root page and V6 page.
- `assets/daveai-v6.css` for the production workspace, responsive device
  layouts, and structural layout-preset styling.
- `patches/agent-runtime-completion-20260724-src/` for the Agent Brain runtime,
  Nginx route, and LiteLLM configuration.
- `games/asteroids/` for the source-backed DaveAI Asteroids canvas runtime.
- `games/checkers-crowning/` for the source-backed Checkers Crowning runtime.
- `daveai-sites-config.json` for the 22-site route inventory.
- `daveai-project-catalog.json` for the 55-entry project catalog.
- `services/daveai-subdomain-suite/` for DIY, Dev, Staging, Fleet, WebSocket,
  and Hermes3D.
- `services/gitea/`, `services/adminer/`, and `services/monitoring/` for the
  three containerized production services.
- `verify-game-runtime-contract.cjs` for game-launch, catalog, and production
  hash contracts.
- `patches/deploy-game-runtime-20260725.sh` for the 2026-07-25 game-runtime
  production release.

`daveai-ui-v6.html` must remain byte-for-byte identical to the copy in the
Agent Brain runtime bundle. Its stylesheet reference must match the canonical
asset under `assets/`. Run this before any deployment:

```powershell
python vps/verify-source-of-truth.py
node vps/verify-game-runtime-contract.cjs
node vps/verify-daveai-ui-contracts.cjs vps/daveai-ui-v6.html
node vps/verify-feature-completion-state-actions.cjs vps/daveai-ui-v6.html
```

The UI contract distinguishes static IDs from IDs explicitly assigned to
runtime-created nodes. It fails on unresolved references and on clickable
`div`/`span` controls that lack a role, keyboard focus, or a keyboard handler,
including click attributes assembled as JavaScript template fragments.
Dialog backdrops are exempt only when their click handler dismisses on the
backdrop itself; every dialog retains a keyboard-operable close control.

The verified route truth is:

- 14 `live` routes returning HTTP 200.
- 8 `auth` routes whose protected root returns the Authelia redirect.
- 0 `soon` routes.

Do not infer `live` from the existence of a hostname or a configured port.
Update the JSON source only after an HTTP route sweep and product-specific
proof.

The Sites route truth is separate from the project catalog product-proof
status. The current 55-entry project catalog contains 30 `live`, 24 `auth`,
and 1 `historical` entry. There are no `needs-proof`, `partial-accepted`,
`needs-fix`, or `provider-ready` entries in the accepted catalog. A project is
accepted as `live` only after it loads, reaches its product-specific ready
state, accepts meaningful user input where applicable, and produces no blocking
console errors in the production shell. Auth-gated projects and any project
with `launchMode: "external"` must open through the external-launch fallback
instead of being embedded in the Action Window iframe.

The 2026-07-25 game-runtime release is `20260725-game-runtime-3`:

- UI SHA-256:
  `a6d8854c11b9ed8cf61b492cfecd51e1cc9f41a90bce7289d64061cc8705be7b`
- CSS SHA-256:
  `42e4bcd73a92b1ea5ddaac0d61943fe7ba7b7539024b3847e81f5b94fc8ec164`
- Project catalog SHA-256:
  `7b45d0f48af72178666257c483ce630d321654e14940eee7bf2d410319faed48`
- Asteroids HTML SHA-256:
  `16442f0ef4e6ed3e8e8bb1ec3b3ca70818aa60c498d08137d8b2a04af31f4856`
- Asteroids CSS SHA-256:
  `3d3ec9e8c7dcbb5dd48fc386c1b727adc8e5387f891a81b0b5baed427058245a`
- Asteroids JS SHA-256:
  `bf456aa8fb4d16cf754244659033e7af26e280fd6d9015e5c43e8a6e1163a0c2`
- Checkers Crowning HTML SHA-256:
  `c5d512742c8ea1bd41bb37bce7725d338698140f9fa75f682f4aab203bf21d66`
- Checkers Crowning CSS SHA-256:
  `8014c98856c671ccdf3231683bc78a9a41b8f78797569e633439987b209b7685`
- Checkers Crowning JS SHA-256:
  `14f2382d32edcaecf00cd4cdfe8faa453641361843824fd354d5c9d3e4b9abac`
- Production backup:
  `/opt/daveai/backups/20260725T194450Z-game-runtime`
- StreamHub channel-data backup:
  `/opt/daveai/backups/20260725T194158Z-streamhub-public-hls`

Public HTML may contain a Cloudflare JavaScript-detection injection that is not
present in the origin file. `verify-game-runtime-contract.cjs --base-url
https://daveai.tech` normalizes only that known edge transform and reports the
transform before comparing the normalized production HTML hash.

The nine services completed on 2026-07-25 were accepted individually before
their labels changed. Their product evidence is recorded under task
`daveai-nine-services-completion-20260725`; the final per-service entry is
`ev_1b374693551fbcd1`.

The canvas Code/Preview switch is a workspace-surface control. It must not
overwrite the selected global DaveAI mode. Sites `live` and `auth` labels must
also remain visibly distinct, not only present in the DOM.

Production copies:

- `/var/www/agentic-website/index.html`
- `/var/www/agentic-website/daveai-ui-v6.html`
- `/var/www/agentic-website/assets/daveai-v6.css`
- `/var/www/agentic-website/daveai-project-catalog.json`
- `/var/www/agentic-website/games/asteroids/{index.html,styles.css,game.js}`
- `/var/www/agentic-website/games/checkers-crowning/{index.html,styles.css,game.js}`
- `/opt/daveai/daveai-sites-config.json`
- `/opt/daveai-subdomain-suite/`
- `/opt/daveai/services/{gitea,adminer,monitoring}/`

Agent runtime files are installed under `/opt/agent-brain/`.
