'use strict';

const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = __dirname;
const baseUrlFlag = process.argv.indexOf('--base-url');
const baseUrl = baseUrlFlag >= 0 ? process.argv[baseUrlFlag + 1].replace(/\/+$/, '') : '';
const release = '20260725-game-runtime-3';
const paths = {
  ui: path.join(root, 'daveai-ui-v6.html'),
  catalog: path.join(root, 'daveai-project-catalog.json'),
  gameHtml: path.join(root, 'games', 'asteroids', 'index.html'),
  gameCss: path.join(root, 'games', 'asteroids', 'styles.css'),
  gameJs: path.join(root, 'games', 'asteroids', 'game.js'),
  checkersHtml: path.join(root, 'games', 'checkers-crowning', 'index.html'),
  checkersCss: path.join(root, 'games', 'checkers-crowning', 'styles.css'),
  checkersJs: path.join(root, 'games', 'checkers-crowning', 'game.js'),
};

function read(file) {
  return fs.readFileSync(file, 'utf8');
}

function sha256(value) {
  return crypto.createHash('sha256').update(value).digest('hex');
}

function normalizeCloudflareHtml(value) {
  return value.replace(
    /<script>\(function\(\)\{function c\(\)\{[\s\S]*?challenge-platform\/scripts\/jsd\/main\.js[\s\S]*?<\/script>(?=<\/body>)/g,
    '',
  );
}

async function fetchText(url) {
  const response = await fetch(url, {
    cache: 'no-store',
    headers: {
      'Cache-Control': 'no-cache',
      'User-Agent': 'DaveAI-Game-Runtime-Contract/1.0',
    },
    signal: AbortSignal.timeout(15000),
  });
  assert.equal(response.status, 200, `${url} returned HTTP ${response.status}`);
  return response.text();
}

async function main() {
  Object.values(paths).forEach((file) => assert.ok(fs.existsSync(file), `missing ${file}`));

  const ui = read(paths.ui);
  const catalogText = read(paths.catalog);
  const catalog = JSON.parse(catalogText);
  const gameHtml = read(paths.gameHtml);
  const gameCss = read(paths.gameCss);
  const gameJs = read(paths.gameJs);
  const checkersHtml = read(paths.checkersHtml);
  const checkersCss = read(paths.checkersCss);
  const checkersJs = read(paths.checkersJs);

  assert.match(ui, new RegExp(`/assets/daveai-v6\\.css\\?v=${release}`));
  assert.match(
    ui,
    /<button type="button" class="game-card \$\{i === _carouselIndex \? 'active' : ''\}"[\s\S]*data-game-action="launch" data-index="\$\{i\}"/,
    'carousel cards must be native launch buttons with bound launch actions',
  );
  assert.match(ui, /function bindCarouselActionButtons\(\)[\s\S]*data-game-action="launch"[\s\S]*addEventListener\('click'/);
  assert.match(ui, /Object\.assign\(window,[\s\S]*demoPlay[\s\S]*launchCarouselGame[\s\S]*setPreviewUrl/);
  assert.match(ui, /voice greeting unavailable/);
  assert.match(ui, /function launchCarouselGame\(index\)[\s\S]*selectCarouselGame\(index\);[\s\S]*demoPlay\(\);/);
  assert.match(ui, /function shouldLaunchExternally\(project\)[\s\S]*project\.status[\s\S]*=== 'auth'/);
  assert.match(
    ui,
    /if \(shouldLaunchExternally\(launchProject\)\)[\s\S]*window\.open\(target, '_blank', 'noopener,noreferrer'\)/,
  );

  assert.ok(catalog.statusDefinitions, 'catalog status definitions are required');
  assert.match(catalog.statusDefinitions.live, /ready state/i);
  assert.match(catalog.statusDefinitions.live, /input/i);
  assert.match(catalog.statusDefinitions.auth, /externally/i);

  const projects = catalog.projects || [];
  const projectById = new Map(projects.map((project) => [project.id, project]));
  const statusCounts = projects.reduce((counts, project) => {
    counts[project.status] = (counts[project.status] || 0) + 1;
    return counts;
  }, {});
  assert.deepEqual(
    statusCounts,
    { live: 30, auth: 24, historical: 1 },
    'catalog must have no remaining needs-proof or partial-accepted entries',
  );
  assert.equal(projectById.get('srv-studio')?.status, 'live', 'Studio must be browser-proven live');
  assert.equal(projectById.get('srv-web-pages')?.status, 'live', 'Web Pages must be browser-proven live');
  assert.equal(projectById.get('srv-voice-landing')?.status, 'live', 'Voice Landing must be browser-proven live');
  assert.equal(projectById.get('srv-streamhub')?.status, 'live', 'StreamHub playback must be browser-proven live');
  assert.equal(projectById.get('srv-windsurf')?.status, 'auth', 'Windsurf must remain auth-gated');
  assert.equal(projectById.get('srv-windsurf')?.launchMode, 'external', 'Windsurf auth flow must launch externally');
  const authProjects = projects.filter((project) => project.status === 'auth');
  assert.ok(authProjects.length > 0, 'expected authentication-gated projects');
  assert.deepEqual(
    authProjects.filter((project) => project.launchMode !== 'external').map((project) => project.id),
    [],
    'every authentication-gated project must launch externally',
  );

  const liveGames = projects.filter((project) => project.cat === 'games' && project.status === 'live');
  assert.deepEqual(
    liveGames.map((project) => project.id).sort(),
    [
      'srv-arcade',
      'srv-arcade-pacman',
      'srv-arcade-snake',
      'srv-arcade-tetris',
      'srv-arcade-towerdefense',
      'srv-asteroids',
      'srv-game-breakout',
      'srv-game-checkers',
      'srv-game-checkers-crowning',
      'srv-game-chess',
      'srv-game-memory',
      'srv-game-pacman',
      'srv-game-snake',
      'srv-game-tictactoe',
      'srv-game-tictactoe-ai',
      'srv-game-wheel-hangman',
      'srv-siege-td',
      'srv-td2',
    ],
    'only runtime-proven games may be live',
  );
  assert.ok(liveGames.every((project) => project.embed === true), 'live games must be same-origin embeddable');

  assert.match(gameHtml, new RegExp(`data-release="${release}"`));
  assert.match(gameHtml, new RegExp(`game\\.js\\?v=${release}`));
  assert.match(gameHtml, /id="game-canvas"[\s\S]*tabindex="0"/);
  assert.match(gameHtml, /id="start-game">Start mission<\/button>/);
  assert.match(gameJs, /window\.__daveaiGameDiagnostics = diagnostics/);
  assert.match(gameJs, /document\.body\.dataset\.gameReady = String\(diagnostics\.ready\)/);
  assert.match(gameJs, /diagnostics\.shotsFired \+= 1/);
  assert.match(gameJs, /recordInput\('fire'\)/);
  assert.doesNotMatch(gameJs, /fromSubscription|azureKey|speechSynthesisVoiceName/i);
  assert.doesNotMatch(gameJs, /(?:api|secret|subscription)[_-]?key\s*[:=]\s*['"][A-Za-z0-9+/=_-]{20,}/i);
  new vm.Script(gameJs, { filename: paths.gameJs });

  assert.match(checkersHtml, new RegExp(`data-release="${release}"`));
  assert.match(checkersHtml, new RegExp(`game\\.js\\?v=${release}`));
  assert.match(checkersHtml, /id="board"[\s\S]*role="grid"/);
  assert.match(checkersHtml, /id="crown-proof"/);
  assert.match(checkersJs, /window\.__checkersCrowningDiagnostics = diagnostics/);
  assert.match(checkersJs, /document\.body\.dataset\.gameReady = String\(diagnostics\.ready\)/);
  assert.match(checkersJs, /document\.body\.dataset\.crownedCount = String\(diagnostics\.crownedCount\)/);
  assert.match(checkersJs, /seedCrownProof/);
  assert.match(checkersJs, /crownedCount \+= 1/);
  assert.match(checkersJs, /piece\.king = true/);
  assert.doesNotMatch(checkersJs, /fromSubscription|azureKey|speechSynthesisVoiceName/i);
  new vm.Script(checkersJs, { filename: paths.checkersJs });

  const localHashes = {
    ui: sha256(ui),
    catalog: sha256(catalogText),
    asteroidsHtml: sha256(gameHtml),
    asteroidsCss: sha256(gameCss),
    asteroidsJs: sha256(gameJs),
    checkersHtml: sha256(checkersHtml),
    checkersCss: sha256(checkersCss),
    checkersJs: sha256(checkersJs),
  };
  const proof = {
    schema: 'daveai-game-runtime-contract/v1',
    release,
    source: 'pass',
    liveGames: liveGames.map((project) => project.id),
    authExternalProjects: authProjects.map((project) => project.id),
    localHashes,
  };

  if (baseUrl) {
    const cacheBust = `proof=${Date.now()}`;
    const [
      publicUi,
      publicCatalog,
      publicGameHtml,
      publicGameCss,
      publicGameJs,
      publicCheckersHtml,
      publicCheckersCss,
      publicCheckersJs,
    ] = await Promise.all([
      fetchText(`${baseUrl}/?${cacheBust}`),
      fetchText(`${baseUrl}/daveai-project-catalog.json?${cacheBust}`),
      fetchText(`${baseUrl}/games/asteroids/index.html?${cacheBust}`),
      fetchText(`${baseUrl}/games/asteroids/styles.css?${cacheBust}`),
      fetchText(`${baseUrl}/games/asteroids/game.js?${cacheBust}`),
      fetchText(`${baseUrl}/games/checkers-crowning/index.html?${cacheBust}`),
      fetchText(`${baseUrl}/games/checkers-crowning/styles.css?${cacheBust}`),
      fetchText(`${baseUrl}/games/checkers-crowning/game.js?${cacheBust}`),
    ]);
    assert.match(publicUi, new RegExp(`/assets/daveai-v6\\.css\\?v=${release}`));
    assert.equal(publicCatalog, catalogText, 'production project catalog differs from source');
    const normalizedPublicGameHtml = normalizeCloudflareHtml(publicGameHtml);
    assert.equal(normalizedPublicGameHtml, gameHtml, 'production Asteroids HTML differs after Cloudflare normalization');
    assert.equal(publicGameCss, gameCss, 'production Asteroids CSS differs from source');
    assert.equal(publicGameJs, gameJs, 'production Asteroids JavaScript differs from source');
    const normalizedPublicCheckersHtml = normalizeCloudflareHtml(publicCheckersHtml);
    assert.equal(normalizedPublicCheckersHtml, checkersHtml, 'production Checkers Crowning HTML differs after Cloudflare normalization');
    assert.equal(publicCheckersCss, checkersCss, 'production Checkers Crowning CSS differs from source');
    assert.equal(publicCheckersJs, checkersJs, 'production Checkers Crowning JavaScript differs from source');
    proof.production = {
      status: 'pass',
      htmlTransform: publicGameHtml === gameHtml ? 'none' : 'cloudflare-jsd-normalized',
      normalizedAsteroidsHtmlSha256: sha256(normalizedPublicGameHtml),
      catalogSha256: sha256(publicCatalog),
      asteroidsCssSha256: sha256(publicGameCss),
      asteroidsJsSha256: sha256(publicGameJs),
      normalizedCheckersHtmlSha256: sha256(normalizedPublicCheckersHtml),
      checkersCssSha256: sha256(publicCheckersCss),
      checkersJsSha256: sha256(publicCheckersJs),
    };
  }

  process.stdout.write(`${JSON.stringify(proof, null, 2)}\n`);
}

main().catch((error) => {
  process.stderr.write(`${error.stack}\n`);
  process.exitCode = 1;
});
