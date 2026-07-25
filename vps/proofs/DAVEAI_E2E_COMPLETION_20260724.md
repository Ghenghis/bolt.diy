# DaveAI End-to-End Completion Report

- Date: 2026-07-25
- Production: https://daveai.tech/
- Brain: healthy, version 4.0.0
- Canonical UI source SHA-256: `5f16e88fce3d577571fe885a1842a402f74a1e95103102ec3b76138553361bbc`
- Canonical CSS source SHA-256: `42e4bcd73a92b1ea5ddaac0d61943fe7ba7b7539024b3847e81f5b94fc8ec164`
- Canonical project catalog SHA-256: `1e77e1b555d3208bee78262202c5e21f3a03cf36d241bfdd827afd375cb6df8d`
- Canonical Asteroids HTML SHA-256: `51400b7a05d2af8fb2cef5f5bbd6a1916a46e1320083ffa9dccd5cb30ebadb3c`
- Canonical Asteroids CSS SHA-256: `3d3ec9e8c7dcbb5dd48fc386c1b727adc8e5387f891a81b0b5baed427058245a`
- Canonical Asteroids JS SHA-256: `bd67ba56667338db78b8fa95f1442574f7287ec4902645a823768456a1d3602d`
- Game-runtime deployment backup: `/opt/daveai/backups/20260725T133430Z-game-runtime`

## Outcome

The DaveAI website shell, project-building workflow, voice workflow, files
workspace, agent routing, approval gates, project isolation, and production
preview path completed their end-to-end pass for the audited surfaces. The
2026-07-25 game-runtime repair below supersedes earlier carousel/game wording
that proved selection/accessibility but not playable runtime behavior.

The root page and V6 page contain the same deployed HTML. The Brain reports 120
live runtime tools and four agents: Supervisor, Coder, Asset, and QA.

The deployed origin UI is byte-identical to both canonical repository copies.
The game-runtime follow-up below is deployed with matching production hashes
and the `20260725-game-runtime-1` stylesheet release key.

Cloudflare injects a per-request challenge/beacon block into the public HTML
response. The origin files match the canonical UI hash above exactly; removing
only those edge-injected blocks and their insertion newline from the public
response reproduces the same hash.

A source-of-truth verifier blocks deployment when the UI copies, the responsive
stylesheet contract, Sites truth, critical project statuses, mode/workspace
state rules, or status-label contrast drift.

## Game Runtime Repair

The 2026-07-25 game-runtime release fixed the production symptom where game
cards could be selected but did not actually launch a playable game.

- Carousel cards are native buttons and activation calls
  `launchCarouselGame(index)`, which selects the card and immediately launches
  the selected project through the existing preview path.
- Auth-gated projects and `launchMode: "external"` entries open through a
  same-origin launch fallback instead of being trapped in the Action Window
  iframe.
- DaveAI Asteroids was rebuilt as a source-backed canvas game under
  `games/asteroids/` with keyboard, pointer, touch, pause, restart, and
  diagnostics support.
- The old malformed Asteroids public bundle path now returns 404; the
  deploy-time backup is
  `/opt/daveai/backups/20260725T133430Z-game-runtime`.

Production browser proof collected during this release:

- DaveAI Asteroids launched from the production shell into
  `https://daveai.tech/games/asteroids/index.html`; after Start, ArrowRight,
  Space, and Pause, diagnostics reported `ready=true`, `running=true`,
  `paused=true`, `inputs=3`, `shots=1`, and `last=fire`. The visual snapshot
  showed the canvas scene with ship, asteroids, and score movement after a
  bullet hit.
- Daves Siege TD launched from the production shell into
  `https://daveai.tech/games/daves-siege-td/index.html`, booted, and reached
  the campaign/stage-selection flow without console errors or warnings.
- DaveAI TD2 launched from the production shell into
  `https://daveai.tech/games/daveai-td2/index.html`, loaded its Phaser/WebGL
  canvas, and accepted the Play -> World -> Level -> Next Wave path to Wave
  1/3 without console errors or warnings.
- DaveAI Dev did not embed the protected origin. The Action Window showed the
  same-origin launch fallback with an `Open Project` link targeting
  `https://dev.daveai.tech/` and `rel="noopener"`. Automated browser popup
  observation did not show a spawned tab, so the durable proof is the fallback
  link semantics plus the direct route headers below.

Direct protected-route facts collected on 2026-07-25 13:44:59 GMT:

- `https://dev.daveai.tech/` returned HTTP 302 to
  `https://auth.daveai.tech/?rd=https://dev.daveai.tech/` with
  `x-frame-options: DENY`.
- `https://game.daveai.tech/` returned HTTP 302 to
  `https://auth.daveai.tech/?rd=https://game.daveai.tech/` with
  `x-frame-options: SAMEORIGIN`.

Final production contract verification passed with:

```powershell
node vps/verify-game-runtime-contract.cjs --base-url https://daveai.tech
```

The verifier reported `source pass`, `production.status pass`, a known
`cloudflare-jsd-normalized` public HTML transform, exact production CSS/catalog
hashes, and a normalized production Asteroids HTML hash matching the canonical
source.

## Responsive Workspace Completion

The structural workspace-preset follow-up is deployed and verified in the live
site. All 12 presets were exercised through the production layout picker in
both Mobile and Tablet modes.

- Tablet retained its 768-pixel action window across every preset.
- Mobile retained its 375-pixel action window across every preset.
- Compact, expanded, minimal, top-docked, bottom-docked, rail-free, wide-rail,
  left-Activity, right-Activity, and Activity-free variants changed actual
  workspace geometry rather than only colour.
- Chronicle opened a 420-pixel Activity drawer on the left; Horizons opened a
  360-pixel Activity drawer on the right.
- Every preset kept the preview and composer contained with no root, chat,
  composer, or top-bar horizontal overflow.
- The four agent controls retained transparent backgrounds and readable agent
  colours without hover.
- The final browser console contained no errors or warnings.

## Repository Accessibility Follow-up

The repository follow-up on 2026-07-25 completed the legacy click-target and
dynamic-ID audit.

- The Git checkout was safely reconnected to `Ghenghis/bolt.diy` as `origin`
  and `stackblitz-labs/bolt.diy` as `upstream`, both at `main` commit
  `2e254ac19a696394030601bc602f54945b12bfc4`.
- All clickable `div` and `span` controls now expose an interaction role,
  keyboard focus, and Enter/Space activation, except modal backdrops whose
  click handler is only an optional outside-dismiss affordance.
- The 22 static service destinations are native links with safe new-tab
  attributes.
- The stylesheet release key is `20260725-accessibility-1`, ensuring the
  accessibility CSS is fetched instead of an older cached asset.
- `fp-tool-count` is now a real live-status node in the Tools panel.
- Seven referenced IDs are confirmed runtime-created:
  `admin-vps-dash`, `cmd-palette-overlay`, `demo-restore-btn`, `profile-box`,
  `profile-ov`, `shortcuts-ov`, and `typing-ind`.
- The accessibility contract now fails for unresolved ID references or
  non-keyboard click targets, including click attributes assembled as
  JavaScript template fragments.
- The rendered production audit found two history-replay templates that the
  original static tag scan could not see. Normal and filtered history entries
  now expose button semantics, keyboard focus, accessible replay labels, and
  Enter/Space activation. Canonical and runtime-mirror scans both pass with
  zero unresolved IDs, zero unnamed buttons, zero non-keyboard targets, and
  zero non-keyboard dynamic click fragments.
- Production keyboard verification passed for the Tools tab, prompt
  suggestion, preview device switcher, game carousel selection/focus behavior,
  and Voice Studio Presets tab. The game-carousel launch/runtime proof was
  completed later in the 2026-07-25 game-runtime repair. The runtime follow-up
  also passed Enter replay for normal history and
  Space replay for filtered history. The final rendered DOM contained zero
  non-keyboard click targets and zero unnamed buttons. Desktop mode was
  restored, Voice Studio was closed, and the final browser console contained
  no errors or warnings.

## Final Browser Regression

| Surface | Final production result |
|---|---|
| Left flyouts | Projects, Pages, Sites, Tools, Agents, Skills, and Database all opened the correct visible panel |
| Fixed left actions | Deploy, Analytics, and Settings opened the correct full workspace |
| Action modes | Chat, Browser, Build, Code, Files, Research, Solve, Game, Hermes, and Admin/Ops all changed the center action surface |
| Right panel | Activity, Memory, and History selected correctly |
| Mode/right-panel behavior | Memory remained selected through all ten action-mode changes |
| Agent selectors | Supervisor, Coder, QA, and Asset each became the single pressed/selected agent |
| Responsive modes | Desktop, Tablet, Android, and Mobile each changed the preview class; Desktop was restored |
| Canvas controls | Code opened the live Files pane; Preview restored the action window |
| Canvas/mode state | Code no longer overwrites the selected global mode; Preview restores the selected mode and composer action state |
| Locked mode semantics | Admin/Ops remains locked for non-admin users and exposes `aria-disabled="true"` with an admin-role explanation |
| Voice controls | Text, Mic-to-Text, Text-to-Voice, and Full Voice changed visible state correctly; the mode accessibility label now changes with the visible state |
| Voice picker | 99 Azure English Neural voices, one selected voice, open/close passed |
| Voice toggles | Mute, Auto-read, and Think Aloud changed and restored state |
| Voice Studio | Open/close passed; Azure diagnostics reported 4/4 |
| Workspace layouts | 12 cards, one selected layout, apply/close passed |
| Pages action | New Page prepared an editable builder prompt |
| Sites action | New Site prepared an editable builder prompt |
| Database action | `SELECT 1 AS ok` returned one row with `ok: 1` |
| Skills action | Web Builder prepared the matching editable prompt |
| Projects action | DaveAI Website loaded into the preview and closed the flyout |

## Runtime Tool Truth

The previous UI catalog contained 113 hand-authored entries and did not match
the actual runtime. The Tools panel now treats `/api/tools` as authoritative.

- 120 visible tool rows
- 120 unique tool names
- 120 Run buttons
- Missing runtime entries such as `accessibility_check` and
  `zeroclaw_workspace_tree` now appear
- Stale UI-only entries such as `a11y_check` are removed
- The left label, search placeholder, Agents panel, Admin panel, and status bar
  all report the same live count
- Opening `accessibility_check` produced the correct metadata and Run prepared
  the capability-broker request in the composer
- Destructive names continue to prepare approval-gated requests and do not
  execute without approval

## Route and Status Truth

The final route sweep matched every Sites label after the nine remaining
services were completed:

| Label | Count | HTTP proof |
|---|---:|---|
| live | 14 | 14 public routes returned HTTP 200 |
| auth | 8 | 8 protected roots returned the Authelia redirect and their public health checks passed |
| soon | 0 | No Sites entry remains labeled `soon` |

Projects now uses the same hostname truth. DaveAI Dev, Staging, and DIY display
`auth`; Hermes3D displays `live`; the protected game portal remains `auth`. The game carousel
contains only three unique live projects and no protected or duplicate card.
The Sites panel renders all 22 catalog rows with readable, distinct live and
auth badges.

The project catalog also carries product-proof states beyond Sites route
labels: `needs-proof`, `needs-fix`, `provider-ready`, `partial-accepted`, and
`historical`. These are not synonyms for failed HTTP routes. They mean the
route or source has been discovered but still needs product-specific runtime
acceptance before it can be treated as a working project.

## Nine-Service Completion

| Service | Accepted production behavior | Evidence |
|---|---|---|
| DIY Studio | Validated multi-file project scaffolds behind Authelia | `ev_eb85b65e687198da` |
| Developer Console | 4/4 real dependency probes healthy behind Authelia | `ev_8a8671df8e0232de` |
| Staging Gate | Route checks and canonical deployed UI hash passed | `ev_6953ab2794c3efd6` |
| Gitea | Persistent, loopback-only, install-locked repository service | `ev_601951b01a1772fc` |
| Adminer | Private Bolt PostgreSQL network and TCP connectivity proven | `ev_7965946348120e57` |
| Monitoring | Grafana, Prometheus, node-exporter, and six-panel dashboard | `ev_202f2e04efb4e960`, corrected by `ev_99014310b2a74ed0` |
| Fleet | Live redacted PM2/Docker inventory with corrected uptime | `ev_207fb5483a36db91` |
| WebSocket | External WSS TLS upgrade and matching echo | `ev_0bf6cfcd1478c0f3` |
| Hermes3D | Brain 4.0.0, 120 tools, 4/4 agents, browser rotation proof | `ev_1b374693551fbcd1` |

## Voice-to-Project Golden Path

Azure transcription produced this request:

> Create a project called Voice Multi-fileproof. Use index HTML styles, CSS and
> app JS. Display Voice project OK add a styled card and a button that changes
> the status text. Validated and commit it.

The authenticated Coder stream then:

1. Created the owner-scoped project workspace.
2. Materialized `index.html`, `styles.css`, and `app.js`.
3. Ran validation and deterministic repair.
4. Loaded the owner-scoped production preview.
5. Clicked the requested control and proved the text changed from
   `Voice Project OK` to `Status Changed`.
6. Committed only after the completion gate passed.
7. Finished with a clean Git workspace.

Project URL:
https://daveai.tech/user-projects/user-16/18-voice-multi-file-proof/index.html

Commit: `0f7e74b93c89d14812d74739d32bcd22e5bb5dd1`

Hashes:

- `index.html`: `1eb6803c8b9d3826318e27d4522dd3f36bac66ca0186db96d5cd459fa44781ac`
- `styles.css`: `f52fe86d74ba7234fbaece27c033b1fc54ff22cad37ca6051accf1a3a07220f4`
- `app.js`: `6ffce921859e058b062f0495bbb5a0db29101f1b49dd29e9b7465bbd35d61c27`

## Files Workspace

The production Files mode passed:

- authenticated owner-scoped tree load
- file open and editable contents
- save
- new file
- rename
- preview refresh
- project selection persistence

Path overrides remain server-authorized; browser callers cannot escape the
authenticated user's project workspace.

## Security Completion

- Project and stream endpoints require DaveAI authentication.
- Normal users receive owner-scoped projects and files.
- Cross-owner project access is denied.
- Admin-only runtime and infrastructure operations remain admin-gated.
- Destructive tool requests retain explicit approval gates.
- Azure speech synthesis now requires an authenticated DaveAI user.
- Anonymous Azure synthesis returned HTTP 401.
- The browser sends its DaveAI authorization header for Voice Studio diagnostics
  and speech synthesis.

## Proof Artifacts

- `20260724-mode-memory-wiring.png`
- `20260724-tools-runtime-panel.png`
- `20260724-sites-truth-panel.png`
- `20260724-canonical-catalog-truth.png`
- `20260724-canonical-catalog-truth-bottom.png`
- `20260725-hermes3d-live-agent-graph.png`
- `20260724-files-editor.png`
- `20260724-voice-project.png`
- `20260724-voice-build-prompt.mp3`
- `DAVEAI_GAME_RUNTIME_REPAIR_20260725.md`

The 2026-07-25 game-runtime visual snapshots were captured in the Codex
production browser run and recorded as observed scene facts in
`DAVEAI_GAME_RUNTIME_REPAIR_20260725.md`; no new PNG snapshot files were added
to the repository for that run.

Hash-chained evidence ledger entries:

- Production release: `ev_5f3fa08b389e06ca`
- Final browser E2E: `ev_1a4c71a073d55555`
- Voice project E2E: `ev_50d57a6956031f79`
- Canonical source/catalog and final regression: `ev_fa00a46449d12a3c`

## Production Rollback

Latest release rollback:

`/opt/daveai/backups/20260725T133430Z-game-runtime`

Additional focused rollback points:

- `/opt/daveai/backups/20260725T120104Z-runtime-history-a11y`
- `/opt/daveai/backups/20260725T024344Z-canonical-state-contrast`
- `/opt/daveai/backups/20260725T023935Z-canvas-mode-state`
- `/opt/daveai/backups/20260724T220259Z-canonical-source-catalogs`
- `/opt/daveai/backups/20260724T200634Z-carousel-project-truth`
- `/opt/daveai/backups/20260724T200502Z-runtime-tools-project-truth`
- `/opt/daveai/backups/20260724T195825Z-final-ui-truth-tts-auth`

## Operational Boundaries

The main DaveAI website and all nine formerly `soon` subdomain services are
complete for the audited workflow. No Sites entry remains labeled `soon`.
Protected service roots remain labeled `auth` rather than being falsely
represented as public.

Tool Run controls prepare reviewable agent/broker requests. A tool executes
after the user sends that request, and destructive operations still require
approval. The audit did not execute all 120 tools destructively because doing so
would alter or remove live infrastructure.

DaveAI can create and validate complete multi-file projects. Output quality and
speed still depend on the configured model provider; the local fallback model
remains available when cloud routing is unavailable.
