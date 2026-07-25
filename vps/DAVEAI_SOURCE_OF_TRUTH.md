# DaveAI Deployment Source of Truth

The authoritative deployment inputs are:

- `daveai-ui-v6.html` for both the production root page and V6 page.
- `assets/daveai-v6.css` for the production workspace, responsive device
  layouts, and structural layout-preset styling.
- `patches/agent-runtime-completion-20260724-src/` for the Agent Brain runtime,
  Nginx route, and LiteLLM configuration.
- `games/asteroids/` for the source-backed DaveAI Asteroids canvas runtime.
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
status. The current 55-entry project catalog contains 13 `live`, 8 `auth`, 19
`needs-proof`, 1 `historical`, 1 `needs-fix`, 1 `partial-accepted`, and 12
`provider-ready` entries. A game is accepted as `live` only after it boots,
renders its primary play surface, accepts user input, and produces no blocking
console errors in the production shell. Auth-gated projects and any project
with `launchMode: "external"` must open through the external-launch fallback
instead of being embedded in the Action Window iframe.

The 2026-07-25 game-runtime release is `20260725-game-runtime-1`:

- UI SHA-256:
  `5f16e88fce3d577571fe885a1842a402f74a1e95103102ec3b76138553361bbc`
- CSS SHA-256:
  `42e4bcd73a92b1ea5ddaac0d61943fe7ba7b7539024b3847e81f5b94fc8ec164`
- Project catalog SHA-256:
  `1e77e1b555d3208bee78262202c5e21f3a03cf36d241bfdd827afd375cb6df8d`
- Asteroids HTML SHA-256:
  `51400b7a05d2af8fb2cef5f5bbd6a1916a46e1320083ffa9dccd5cb30ebadb3c`
- Asteroids CSS SHA-256:
  `3d3ec9e8c7dcbb5dd48fc386c1b727adc8e5387f891a81b0b5baed427058245a`
- Asteroids JS SHA-256:
  `bd67ba56667338db78b8fa95f1442574f7287ec4902645a823768456a1d3602d`
- Production backup:
  `/opt/daveai/backups/20260725T133430Z-game-runtime`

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
- `/opt/daveai/daveai-sites-config.json`
- `/opt/daveai-subdomain-suite/`
- `/opt/daveai/services/{gitea,adminer,monitoring}/`

Agent runtime files are installed under `/opt/agent-brain/`.
