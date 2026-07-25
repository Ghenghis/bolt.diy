# DaveAI Game Runtime Repair Proof

- Date: 2026-07-25
- Production: https://daveai.tech/
- Release key: `20260725-game-runtime-3`
- Production backup: `/opt/daveai/backups/20260725T173554Z-game-runtime`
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
- Checkers Crowning was replaced with a source-backed
  `games/checkers-crowning/` route. The former catalog target opened a Wheel of
  Fortune page; the new route exposes body `data-*` diagnostics and verifies
  crowning into a king.
- Game-launch voice greeting is opt-in (`_vsState.narration.gameLaunch === true`)
  so normal game launch does not consume TTS quota or emit warning noise.
- Hermes Web UI, Apps Launcher, and provider-gated IPTV apps are cataloged as
  `auth` + external launch because unauthenticated route checks redirect to
  login/auth.
- `verify-game-runtime-contract.cjs` now checks the source contracts and can
  verify production hashes with known Cloudflare HTML injection normalized.
- `patches/deploy-game-runtime-20260725.sh` deploys the exact source hashes,
  creates a backup, swaps the public Asteroids and Checkers Crowning directories atomically, and
  verifies production after deployment.

## Release hashes

| Artifact | SHA-256 |
|---|---|
| `vps/daveai-ui-v6.html` | `a6d8854c11b9ed8cf61b492cfecd51e1cc9f41a90bce7289d64061cc8705be7b` |
| `vps/assets/daveai-v6.css` | `42e4bcd73a92b1ea5ddaac0d61943fe7ba7b7539024b3847e81f5b94fc8ec164` |
| `vps/daveai-project-catalog.json` | `fa32d173d5739fc00fe927edfd2fbdaa55d863b66dd67e64c56a48f2a7038f60` |
| `vps/games/asteroids/index.html` | `16442f0ef4e6ed3e8e8bb1ec3b3ca70818aa60c498d08137d8b2a04af31f4856` |
| `vps/games/asteroids/styles.css` | `3d3ec9e8c7dcbb5dd48fc386c1b727adc8e5387f891a81b0b5baed427058245a` |
| `vps/games/asteroids/game.js` | `bf456aa8fb4d16cf754244659033e7af26e280fd6d9015e5c43e8a6e1163a0c2` |
| `vps/games/checkers-crowning/index.html` | `c5d512742c8ea1bd41bb37bce7725d338698140f9fa75f682f4aab203bf21d66` |
| `vps/games/checkers-crowning/styles.css` | `8014c98856c671ccdf3231683bc78a9a41b8f78797569e633439987b209b7685` |
| `vps/games/checkers-crowning/game.js` | `14f2382d32edcaecf00cd4cdfe8faa453641361843824fd354d5c9d3e4b9abac` |

## Deployment proof

The production deploy completed with:

```text
backup=/opt/daveai/backups/20260725T173554Z-game-runtime
release=20260725-game-runtime-3
html_sha256=a6d8854c11b9ed8cf61b492cfecd51e1cc9f41a90bce7289d64061cc8705be7b
css_sha256=42e4bcd73a92b1ea5ddaac0d61943fe7ba7b7539024b3847e81f5b94fc8ec164
catalog_sha256=fa32d173d5739fc00fe927edfd2fbdaa55d863b66dd67e64c56a48f2a7038f60
asteroids_html_sha256=16442f0ef4e6ed3e8e8bb1ec3b3ca70818aa60c498d08137d8b2a04af31f4856
asteroids_css_sha256=3d3ec9e8c7dcbb5dd48fc386c1b727adc8e5387f891a81b0b5baed427058245a
asteroids_js_sha256=bf456aa8fb4d16cf754244659033e7af26e280fd6d9015e5c43e8a6e1163a0c2
checkers_html_sha256=c5d512742c8ea1bd41bb37bce7725d338698140f9fa75f682f4aab203bf21d66
checkers_css_sha256=8014c98856c671ccdf3231683bc78a9a41b8f78797569e633439987b209b7685
checkers_js_sha256=14f2382d32edcaecf00cd4cdfe8faa453641361843824fd354d5c9d3e4b9abac
homepage=ok catalog=ok asteroids=ok checkers=ok brain=ok
```

The old malformed Asteroids bundle URL now returns 404 from the public site.
Its pre-repair copy is preserved only in the production backup above.

## Browser runtime proof

| Surface | Production observation | Result |
|---|---|---|
| DaveAI Asteroids card | First-visit flow `Desktop -> Skip Intro -> Asteroids card` loaded `https://daveai.tech/games/asteroids/index.html` in the Action Window iframe. Frame proof: `canvasCount=1`, `Start mission` present, title text present, zero console errors, zero warnings. | Pass |
| DaveAI Asteroids direct runtime | Direct production runtime reported `body[data-release="20260725-game-runtime-3"]`, `gameReady=true`, `gameRunning=true`, `inputEvents=4`, `shotsFired=1`, `lastInput=Space`; Pause set `gamePaused=true`; Restart reset counters; zero console errors. | Pass |
| Checkers Crowning direct runtime | Direct production runtime `https://daveai.tech/games/checkers-crowning/index.html?e2e=crown` reported `body[data-release="20260725-game-runtime-3"]`, `gameReady=true`, `moveCount=1`, `crownedCount=1`, `lastMove=1,2->0,3`, `kingCount=1`, status `Crowned! The piece is now a king.`, zero console errors/warnings. | Pass |
| Checkers Crowning card | Production homepage carousel showed 18 live game cards. Clicking the visible `Play Checkers Crowning` card changed the active card/title to Checkers Crowning, set `#preview-frame` to `https://daveai.tech/games/checkers-crowning/index.html`, displayed `#game-ctrl-bar` as `PLAYING`, and the iframe exposed `#board` with `gameReady=true`. | Pass |
| Daves Siege TD card | First-visit flow loaded `https://daveai.tech/games/daves-siege-td/index.html` in the Action Window iframe. Frame proof: `Play Campaign` present, zero console errors, zero warnings. | Pass |
| DaveAI TD2 card | First-visit flow loaded `https://daveai.tech/games/daveai-td2/index.html` in the Action Window iframe. Frame proof: `canvasCount=1`, zero console errors, zero warnings. | Pass |
| Auth-gated DaveAI Dev | The protected origin was not embedded. The Action Window showed the same-origin launch fallback with `Open Project` linking to `https://dev.daveai.tech/`, `target="_blank"`, and `rel="noopener"`. | Pass |

Legacy game browser proof on production also passed for 14 older routes:
Arcade hub, Arcade Snake, Arcade Pacman, Arcade Tetris, Arcade Tower Defense,
root Snake, root Pacman, Tic Tac Toe, AI Tic Tac Toe, Chess, Checkers,
Breakout, Memory, and Wheel Hangman. Each proof performed a real input and
observed a product-specific state change: overlay/menu transition, wave count,
message/counter/board change, score movement, or canvas visual hash change.
All 14 finished with zero captured console errors or warnings.

Provider IPTV auth proof on production returned HTTP 302 to DaveTV login for
all 13 provider-gated app URLs, so those entries are accepted as `auth`
external launches rather than public playable apps.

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
node --check vps/games/checkers-crowning/game.js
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

The production verifier reported exact CSS, catalog, Asteroids, and Checkers
Crowning hashes. The public HTML response included a known Cloudflare JavaScript
detection injection, which the verifier normalized and reported as
`cloudflare-jsd-normalized` before comparing the canonical hash.

## Rollback

Rollback source:

```text
/opt/daveai/backups/20260725T173554Z-game-runtime
```

Restore from that backup if the game-runtime release must be reverted.
