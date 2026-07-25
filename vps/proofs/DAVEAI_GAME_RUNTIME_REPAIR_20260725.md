# DaveAI Game Runtime Repair Proof

- Date: 2026-07-25
- Production: https://daveai.tech/
- Release key: `20260725-game-runtime-2`
- Production backup: `/opt/daveai/backups/20260725T153119Z-game-runtime`
- Branch: `codex/fix-game-launch-runtime-20260725`

## What was wrong

- Production game cards could be selected but did not launch the selected game.
- DaveAI Asteroids had a malformed public bundle and did not provide a clean,
  source-backed runtime.
- Protected routes such as DaveAI Dev and the game portal were being treated
  like embeddable previews even though their response headers require an
  external launch.
- Older proof language mixed HTTP route availability, carousel accessibility,
  and playable runtime acceptance. Those are now separate proof states.

## What changed

- Game carousel cards are native buttons with `data-game-action="launch"` and
  explicit click listeners. Activating a card selects the card and launches the
  selected project in the Action Window.
- The project loader sends `auth` projects and `launchMode: "external"` entries
  to a same-origin launch fallback with an `Open Project` link rather than
  embedding the protected origin.
- DaveAI Asteroids was rebuilt under `games/asteroids/` with canvas rendering,
  keyboard, pointer, touch, pause, restart, and
  `window.__daveaiGameDiagnostics` runtime proof hooks.
- Game-launch voice greeting is opt-in (`_vsState.narration.gameLaunch === true`)
  so normal game launch does not consume TTS quota or emit warning noise.
- Hermes Web UI and Apps Launcher are cataloged as `auth` + external launch
  because unauthenticated route checks redirect to login/auth.
- `verify-game-runtime-contract.cjs` now checks the source contracts and can
  verify production hashes with known Cloudflare HTML injection normalized.
- `patches/deploy-game-runtime-20260725.sh` deploys the exact source hashes,
  creates a backup, swaps the public Asteroids directory atomically, and
  verifies production after deployment.

## Release hashes

| Artifact | SHA-256 |
|---|---|
| `vps/daveai-ui-v6.html` | `2c17f41d4eef9893d76d5e14e05da47e80fa1b11df412b86a950228edf55d3cd` |
| `vps/assets/daveai-v6.css` | `42e4bcd73a92b1ea5ddaac0d61943fe7ba7b7539024b3847e81f5b94fc8ec164` |
| `vps/daveai-project-catalog.json` | `ac3f4d860c9c161270a9f170c55895ed372922ae6be2fee09dbc74704c710589` |
| `vps/games/asteroids/index.html` | `ad5d3aacfc1530a07501a3cc299db8a691629c33bb1f2cc1824282e9416b5b24` |
| `vps/games/asteroids/styles.css` | `3d3ec9e8c7dcbb5dd48fc386c1b727adc8e5387f891a81b0b5baed427058245a` |
| `vps/games/asteroids/game.js` | `828268e207b81aacc390dd467f9e358fa8d11c34ef6fda2fff6bd8015b1a244a` |

## Deployment proof

The production deploy completed with:

```text
backup=/opt/daveai/backups/20260725T153119Z-game-runtime
release=20260725-game-runtime-2
html_sha256=2c17f41d4eef9893d76d5e14e05da47e80fa1b11df412b86a950228edf55d3cd
css_sha256=42e4bcd73a92b1ea5ddaac0d61943fe7ba7b7539024b3847e81f5b94fc8ec164
catalog_sha256=ac3f4d860c9c161270a9f170c55895ed372922ae6be2fee09dbc74704c710589
asteroids_html_sha256=ad5d3aacfc1530a07501a3cc299db8a691629c33bb1f2cc1824282e9416b5b24
asteroids_css_sha256=3d3ec9e8c7dcbb5dd48fc386c1b727adc8e5387f891a81b0b5baed427058245a
asteroids_js_sha256=828268e207b81aacc390dd467f9e358fa8d11c34ef6fda2fff6bd8015b1a244a
homepage=ok catalog=ok asteroids=ok brain=ok
```

The old malformed Asteroids bundle URL now returns 404 from the public site.
Its pre-repair copy is preserved only in the production backup above.

## Browser runtime proof

| Surface | Production observation | Result |
|---|---|---|
| DaveAI Asteroids card | First-visit flow `Desktop -> Skip Intro -> Asteroids card` loaded `https://daveai.tech/games/asteroids/index.html` in the Action Window iframe. Frame proof: `canvasCount=1`, `Start mission` present, title text present, zero console errors, zero warnings. | Pass |
| DaveAI Asteroids direct runtime | Direct production runtime reported `body[data-release="20260725-game-runtime-2"]`, `gameReady=true`, `gameRunning=true`, `inputEvents=4`, `shotsFired=1`, `lastInput=Space`; Pause set `gamePaused=true`; Restart reset counters; zero console errors. | Pass |
| Daves Siege TD card | First-visit flow loaded `https://daveai.tech/games/daves-siege-td/index.html` in the Action Window iframe. Frame proof: `Play Campaign` present, zero console errors, zero warnings. | Pass |
| DaveAI TD2 card | First-visit flow loaded `https://daveai.tech/games/daveai-td2/index.html` in the Action Window iframe. Frame proof: `canvasCount=1`, zero console errors, zero warnings. | Pass |
| Auth-gated DaveAI Dev | The protected origin was not embedded. The Action Window showed the same-origin launch fallback with `Open Project` linking to `https://dev.daveai.tech/`, `target="_blank"`, and `rel="noopener"`. | Pass |

The visual snapshots for this run were captured in the Codex production browser
session and recorded above as scene facts. They were not exported into the
repository as PNG files.

## Protected-route facts

Direct route checks on 2026-07-25 13:44:59 GMT:

- `https://dev.daveai.tech/` returned HTTP 302 with `Location:
  https://auth.daveai.tech/?rd=https://dev.daveai.tech/` and
  `x-frame-options: DENY`.
- `https://game.daveai.tech/` returned HTTP 302 with `Location:
  https://auth.daveai.tech/?rd=https://game.daveai.tech/` and
  `x-frame-options: SAMEORIGIN`.

Automated popup observation did not show a spawned tab after `window.open`.
That is expected to vary by browser/popup policy, so the accepted durable
behavior is the visible same-origin fallback and safe external link semantics.

## Verification commands

These checks passed for the release candidate:

```powershell
node --check vps/games/asteroids/game.js
node vps/verify-game-runtime-contract.cjs
python vps/verify-source-of-truth.py
node vps/verify-daveai-ui-contracts.cjs vps/daveai-ui-v6.html
node vps/verify-feature-completion-state-actions.cjs vps/daveai-ui-v6.html
bash -n vps/patches/deploy-game-runtime-20260725.sh
```

Production verification passed with:

```powershell
node vps/verify-game-runtime-contract.cjs --base-url https://daveai.tech
```

The production verifier reported exact CSS, catalog, and Asteroids JS/CSS
hashes. The public HTML response included a known Cloudflare JavaScript
detection injection, which the verifier normalized and reported as
`cloudflare-jsd-normalized` before comparing the canonical hash.

## Rollback

Rollback source:

```text
/opt/daveai/backups/20260725T153119Z-game-runtime
```

Restore from that backup if the game-runtime release must be reverted.
