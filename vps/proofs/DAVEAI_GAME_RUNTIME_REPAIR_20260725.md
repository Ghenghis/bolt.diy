# DaveAI Game Runtime Repair Proof

- Date: 2026-07-25
- Production: https://daveai.tech/
- Release key: `20260725-game-runtime-1`
- Production backup: `/opt/daveai/backups/20260725T133430Z-game-runtime`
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

- Game carousel cards are now native buttons. Activating a card calls
  `launchCarouselGame(index)`, which selects the card and launches the selected
  project.
- The project loader sends `auth` projects and `launchMode: "external"` entries
  to a same-origin launch fallback with an `Open Project` link rather than
  embedding the protected origin.
- DaveAI Asteroids was rebuilt under `games/asteroids/` with canvas rendering,
  keyboard, pointer, touch, pause, restart, and
  `window.__daveaiGameDiagnostics` runtime proof hooks.
- `verify-game-runtime-contract.cjs` now checks the source contracts and can
  verify production hashes with known Cloudflare HTML injection normalized.
- `patches/deploy-game-runtime-20260725.sh` deploys the exact source hashes,
  creates a backup, swaps the public Asteroids directory atomically, and
  verifies production after deployment.

## Release hashes

| Artifact | SHA-256 |
|---|---|
| `vps/daveai-ui-v6.html` | `5f16e88fce3d577571fe885a1842a402f74a1e95103102ec3b76138553361bbc` |
| `vps/assets/daveai-v6.css` | `42e4bcd73a92b1ea5ddaac0d61943fe7ba7b7539024b3847e81f5b94fc8ec164` |
| `vps/daveai-project-catalog.json` | `1e77e1b555d3208bee78262202c5e21f3a03cf36d241bfdd827afd375cb6df8d` |
| `vps/games/asteroids/index.html` | `51400b7a05d2af8fb2cef5f5bbd6a1916a46e1320083ffa9dccd5cb30ebadb3c` |
| `vps/games/asteroids/styles.css` | `3d3ec9e8c7dcbb5dd48fc386c1b727adc8e5387f891a81b0b5baed427058245a` |
| `vps/games/asteroids/game.js` | `bd67ba56667338db78b8fa95f1442574f7287ec4902645a823768456a1d3602d` |

## Deployment proof

The production deploy completed with:

```text
backup=/opt/daveai/backups/20260725T133430Z-game-runtime
release=20260725-game-runtime-1
html_sha256=5f16e88fce3d577571fe885a1842a402f74a1e95103102ec3b76138553361bbc
css_sha256=42e4bcd73a92b1ea5ddaac0d61943fe7ba7b7539024b3847e81f5b94fc8ec164
catalog_sha256=1e77e1b555d3208bee78262202c5e21f3a03cf36d241bfdd827afd375cb6df8d
asteroids_html_sha256=51400b7a05d2af8fb2cef5f5bbd6a1916a46e1320083ffa9dccd5cb30ebadb3c
asteroids_css_sha256=3d3ec9e8c7dcbb5dd48fc386c1b727adc8e5387f891a81b0b5baed427058245a
asteroids_js_sha256=bd67ba56667338db78b8fa95f1442574f7287ec4902645a823768456a1d3602d
homepage=ok catalog=ok asteroids=ok brain=ok
```

The old malformed Asteroids bundle URL now returns 404 from the public site.
Its pre-repair copy is preserved only in the production backup above.

## Browser runtime proof

| Surface | Production observation | Result |
|---|---|---|
| DaveAI Asteroids card | Card activation loaded `https://daveai.tech/games/asteroids/index.html` in the Action Window iframe. Start, ArrowRight, Space, and Pause changed diagnostics to `ready=true`, `running=true`, `paused=true`, `inputs=3`, `shots=1`, `last=fire`. | Pass |
| DaveAI Asteroids direct runtime | Canvas rendered ship and asteroids; after a bullet hit, the visible score reached 43. Browser console contained no errors or warnings. | Pass |
| Daves Siege TD card | Card activation loaded `https://daveai.tech/games/daves-siege-td/index.html`; the runtime reached the welcome/campaign/stage-selection flow. | Pass |
| DaveAI TD2 card | Card activation loaded `https://daveai.tech/games/daveai-td2/index.html`; the Phaser/WebGL canvas booted and the Play -> World -> Level -> Next Wave path reached Wave 1/3. | Pass |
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
/opt/daveai/backups/20260725T133430Z-game-runtime
```

Restore from that backup if the game-runtime release must be reverted.
