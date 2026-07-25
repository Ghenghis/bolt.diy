(() => {
  'use strict';

  const canvas = document.getElementById('game-canvas');
  const context = canvas.getContext('2d');
  const scoreNode = document.getElementById('score');
  const livesNode = document.getElementById('lives');
  const levelNode = document.getElementById('level');
  const message = document.getElementById('game-message');
  const messageTitle = document.getElementById('message-title');
  const messageCopy = document.getElementById('message-copy');
  const startButton = document.getElementById('start-game');
  const pauseButton = document.getElementById('pause-game');
  const restartButton = document.getElementById('restart-game');
  const runtimeStatus = document.getElementById('runtime-status');

  const width = canvas.width;
  const height = canvas.height;
  const keys = new Set();
  const diagnostics = {
    release: '20260725-game-runtime-3',
    ready: false,
    running: false,
    paused: false,
    frameCount: 0,
    inputEvents: 0,
    shotsFired: 0,
    score: 0,
    lives: 3,
    level: 1,
    shipX: width / 2,
    shipY: height / 2,
    lastInput: 'none',
  };

  window.__daveaiGameDiagnostics = diagnostics;

  const state = {
    running: false,
    paused: false,
    score: 0,
    lives: 3,
    level: 1,
    lastTime: 0,
    invulnerableFor: 0,
    ship: createShip(),
    bullets: [],
    asteroids: [],
    particles: [],
    stars: createStars(110),
  };

  function createShip() {
    return {
      x: width / 2,
      y: height / 2,
      vx: 0,
      vy: 0,
      angle: -Math.PI / 2,
      radius: 13,
      cooldown: 0,
    };
  }

  function createStars(count) {
    return Array.from({ length: count }, () => ({
      x: Math.random() * width,
      y: Math.random() * height,
      size: 0.5 + Math.random() * 1.7,
      alpha: 0.2 + Math.random() * 0.75,
    }));
  }

  function createAsteroid(radius = 42, x, y) {
    const edge = Math.floor(Math.random() * 4);
    const position = {
      x: x ?? (edge < 2 ? Math.random() * width : edge === 2 ? -radius : width + radius),
      y: y ?? (edge >= 2 ? Math.random() * height : edge === 0 ? -radius : height + radius),
    };
    const heading = Math.atan2(height / 2 - position.y, width / 2 - position.x)
      + (Math.random() - 0.5) * 1.15;
    const speed = 24 + state.level * 4 + Math.random() * 34;
    const vertices = Array.from({ length: 9 }, () => 0.72 + Math.random() * 0.34);
    return {
      ...position,
      vx: Math.cos(heading) * speed,
      vy: Math.sin(heading) * speed,
      radius,
      angle: Math.random() * Math.PI * 2,
      spin: (Math.random() - 0.5) * 0.9,
      vertices,
    };
  }

  function spawnWave() {
    state.asteroids = Array.from({ length: Math.min(4 + state.level, 11) }, () => createAsteroid());
  }

  function syncHud() {
    scoreNode.textContent = String(state.score);
    livesNode.textContent = String(state.lives);
    levelNode.textContent = String(state.level);
    diagnostics.running = state.running;
    diagnostics.paused = state.paused;
    diagnostics.score = state.score;
    diagnostics.lives = state.lives;
    diagnostics.level = state.level;
    diagnostics.shipX = Math.round(state.ship.x);
    diagnostics.shipY = Math.round(state.ship.y);
    publishDiagnostics();
  }

  function publishDiagnostics() {
    document.body.dataset.gameReady = String(diagnostics.ready);
    document.body.dataset.gameRunning = String(diagnostics.running);
    document.body.dataset.gamePaused = String(diagnostics.paused);
    document.body.dataset.inputEvents = String(diagnostics.inputEvents);
    document.body.dataset.shotsFired = String(diagnostics.shotsFired);
    document.body.dataset.lastInput = diagnostics.lastInput;
    document.body.dataset.shipX = String(diagnostics.shipX);
    document.body.dataset.shipY = String(diagnostics.shipY);
  }

  function setRuntimeStatus(text) {
    runtimeStatus.textContent = text;
  }

  function showMessage(title, copy, actionLabel) {
    messageTitle.textContent = title;
    messageCopy.textContent = copy;
    startButton.textContent = actionLabel;
    message.hidden = false;
  }

  function hideMessage() {
    message.hidden = true;
  }

  function startGame() {
    state.running = true;
    state.paused = false;
    state.score = 0;
    state.lives = 3;
    state.level = 1;
    state.invulnerableFor = 1.8;
    state.ship = createShip();
    state.bullets = [];
    state.particles = [];
    diagnostics.inputEvents = 0;
    diagnostics.shotsFired = 0;
    diagnostics.lastInput = 'start-game';
    spawnWave();
    pauseButton.disabled = false;
    pauseButton.textContent = 'Pause';
    hideMessage();
    setRuntimeStatus('Mission active');
    canvas.focus();
    syncHud();
  }

  function togglePause() {
    if (!state.running) return;
    state.paused = !state.paused;
    pauseButton.textContent = state.paused ? 'Resume' : 'Pause';
    setRuntimeStatus(state.paused ? 'Paused' : 'Mission active');
    diagnostics.paused = state.paused;
    publishDiagnostics();
  }

  function endGame() {
    state.running = false;
    state.paused = false;
    pauseButton.disabled = true;
    setRuntimeStatus('Mission ended');
    showMessage('Mission ended', `Final score: ${state.score}. Press Enter or restart to fly again.`, 'Fly again');
    syncHud();
  }

  function recordInput(name) {
    diagnostics.inputEvents += 1;
    diagnostics.lastInput = name;
    publishDiagnostics();
  }

  function shoot() {
    if (!state.running || state.paused || state.ship.cooldown > 0) return;
    const ship = state.ship;
    state.bullets.push({
      x: ship.x + Math.cos(ship.angle) * 17,
      y: ship.y + Math.sin(ship.angle) * 17,
      vx: ship.vx + Math.cos(ship.angle) * 440,
      vy: ship.vy + Math.sin(ship.angle) * 440,
      life: 1.15,
      radius: 2.5,
    });
    ship.cooldown = 0.16;
    diagnostics.shotsFired += 1;
    recordInput('fire');
  }

  function wrap(object, margin = 0) {
    if (object.x < -margin) object.x = width + margin;
    if (object.x > width + margin) object.x = -margin;
    if (object.y < -margin) object.y = height + margin;
    if (object.y > height + margin) object.y = -margin;
  }

  function distanceSquared(a, b) {
    const dx = a.x - b.x;
    const dy = a.y - b.y;
    return dx * dx + dy * dy;
  }

  function addExplosion(x, y, color, count = 12) {
    for (let index = 0; index < count; index += 1) {
      const angle = Math.random() * Math.PI * 2;
      const speed = 35 + Math.random() * 130;
      state.particles.push({
        x,
        y,
        vx: Math.cos(angle) * speed,
        vy: Math.sin(angle) * speed,
        life: 0.35 + Math.random() * 0.55,
        color,
      });
    }
  }

  function breakAsteroid(index) {
    const asteroid = state.asteroids[index];
    state.asteroids.splice(index, 1);
    state.score += Math.round(1800 / asteroid.radius);
    addExplosion(asteroid.x, asteroid.y, '#67e8f9', 14);
    if (asteroid.radius > 24) {
      state.asteroids.push(
        createAsteroid(asteroid.radius * 0.58, asteroid.x, asteroid.y),
        createAsteroid(asteroid.radius * 0.58, asteroid.x, asteroid.y),
      );
    }
  }

  function damageShip() {
    if (state.invulnerableFor > 0) return;
    state.lives -= 1;
    addExplosion(state.ship.x, state.ship.y, '#fbbf24', 24);
    if (state.lives <= 0) {
      endGame();
      return;
    }
    state.ship = createShip();
    state.invulnerableFor = 2.2;
    setRuntimeStatus('Ship restored');
  }

  function update(delta) {
    if (!state.running || state.paused) return;

    const ship = state.ship;
    if (keys.has('ArrowLeft')) ship.angle -= 3.25 * delta;
    if (keys.has('ArrowRight')) ship.angle += 3.25 * delta;
    if (keys.has('ArrowUp')) {
      ship.vx += Math.cos(ship.angle) * 178 * delta;
      ship.vy += Math.sin(ship.angle) * 178 * delta;
    }
    ship.vx *= Math.pow(0.985, delta * 60);
    ship.vy *= Math.pow(0.985, delta * 60);
    ship.x += ship.vx * delta;
    ship.y += ship.vy * delta;
    ship.cooldown = Math.max(0, ship.cooldown - delta);
    state.invulnerableFor = Math.max(0, state.invulnerableFor - delta);
    wrap(ship, ship.radius);

    state.bullets.forEach((bullet) => {
      bullet.x += bullet.vx * delta;
      bullet.y += bullet.vy * delta;
      bullet.life -= delta;
      wrap(bullet, 4);
    });
    state.bullets = state.bullets.filter((bullet) => bullet.life > 0);

    state.asteroids.forEach((asteroid) => {
      asteroid.x += asteroid.vx * delta;
      asteroid.y += asteroid.vy * delta;
      asteroid.angle += asteroid.spin * delta;
      wrap(asteroid, asteroid.radius);
    });

    for (let bulletIndex = state.bullets.length - 1; bulletIndex >= 0; bulletIndex -= 1) {
      let hit = false;
      for (let asteroidIndex = state.asteroids.length - 1; asteroidIndex >= 0; asteroidIndex -= 1) {
        const bullet = state.bullets[bulletIndex];
        const asteroid = state.asteroids[asteroidIndex];
        if (distanceSquared(bullet, asteroid) <= (asteroid.radius + bullet.radius) ** 2) {
          breakAsteroid(asteroidIndex);
          state.bullets.splice(bulletIndex, 1);
          hit = true;
          break;
        }
      }
      if (hit) continue;
    }

    if (state.invulnerableFor <= 0) {
      const collision = state.asteroids.some(
        (asteroid) => distanceSquared(ship, asteroid) <= (asteroid.radius + ship.radius * 0.8) ** 2,
      );
      if (collision) damageShip();
    }

    state.particles.forEach((particle) => {
      particle.x += particle.vx * delta;
      particle.y += particle.vy * delta;
      particle.life -= delta;
    });
    state.particles = state.particles.filter((particle) => particle.life > 0);

    if (state.running && state.asteroids.length === 0) {
      state.level += 1;
      state.invulnerableFor = 1.5;
      spawnWave();
      setRuntimeStatus(`Wave ${state.level}`);
    }

    syncHud();
  }

  function drawShip() {
    const ship = state.ship;
    if (state.invulnerableFor > 0 && Math.floor(state.invulnerableFor * 8) % 2 === 0) return;
    context.save();
    context.translate(ship.x, ship.y);
    context.rotate(ship.angle);
    context.strokeStyle = '#e0f2fe';
    context.fillStyle = 'rgba(14, 165, 233, 0.25)';
    context.lineWidth = 2;
    context.beginPath();
    context.moveTo(18, 0);
    context.lineTo(-12, -10);
    context.lineTo(-7, 0);
    context.lineTo(-12, 10);
    context.closePath();
    context.fill();
    context.stroke();
    if (keys.has('ArrowUp') && state.running && !state.paused) {
      context.strokeStyle = '#fbbf24';
      context.beginPath();
      context.moveTo(-9, -5);
      context.lineTo(-20 - Math.random() * 7, 0);
      context.lineTo(-9, 5);
      context.stroke();
    }
    context.restore();
  }

  function drawAsteroid(asteroid) {
    context.save();
    context.translate(asteroid.x, asteroid.y);
    context.rotate(asteroid.angle);
    context.strokeStyle = '#94a3b8';
    context.fillStyle = 'rgba(51, 65, 85, 0.55)';
    context.lineWidth = 2;
    context.beginPath();
    asteroid.vertices.forEach((scale, index) => {
      const angle = (index / asteroid.vertices.length) * Math.PI * 2;
      const x = Math.cos(angle) * asteroid.radius * scale;
      const y = Math.sin(angle) * asteroid.radius * scale;
      if (index === 0) context.moveTo(x, y);
      else context.lineTo(x, y);
    });
    context.closePath();
    context.fill();
    context.stroke();
    context.restore();
  }

  function render() {
    const gradient = context.createRadialGradient(width / 2, height / 2, 20, width / 2, height / 2, width * 0.7);
    gradient.addColorStop(0, '#0f172a');
    gradient.addColorStop(1, '#020617');
    context.fillStyle = gradient;
    context.fillRect(0, 0, width, height);

    state.stars.forEach((star) => {
      context.globalAlpha = star.alpha;
      context.fillStyle = '#e0f2fe';
      context.fillRect(star.x, star.y, star.size, star.size);
    });
    context.globalAlpha = 1;

    state.asteroids.forEach(drawAsteroid);
    state.bullets.forEach((bullet) => {
      context.fillStyle = '#fde68a';
      context.shadowColor = '#fbbf24';
      context.shadowBlur = 10;
      context.beginPath();
      context.arc(bullet.x, bullet.y, bullet.radius, 0, Math.PI * 2);
      context.fill();
    });
    context.shadowBlur = 0;

    state.particles.forEach((particle) => {
      context.globalAlpha = Math.max(0, particle.life * 1.8);
      context.fillStyle = particle.color;
      context.fillRect(particle.x, particle.y, 2.5, 2.5);
    });
    context.globalAlpha = 1;
    drawShip();

    if (state.paused) {
      context.fillStyle = 'rgba(2, 6, 23, 0.72)';
      context.fillRect(0, 0, width, height);
      context.fillStyle = '#f8fafc';
      context.font = '700 34px system-ui';
      context.textAlign = 'center';
      context.fillText('PAUSED', width / 2, height / 2);
    }
  }

  function frame(timestamp) {
    const delta = Math.min((timestamp - state.lastTime) / 1000 || 0, 0.033);
    state.lastTime = timestamp;
    update(delta);
    render();
    diagnostics.frameCount += 1;
    requestAnimationFrame(frame);
  }

  function handleKeyDown(event) {
    const accepted = ['ArrowLeft', 'ArrowRight', 'ArrowUp', 'Space', 'Enter', 'KeyP'];
    if (!accepted.includes(event.code)) return;
    event.preventDefault();
    recordInput(event.code);
    if (event.code === 'Enter' && !state.running) {
      startGame();
      return;
    }
    if (event.code === 'KeyP') {
      togglePause();
      return;
    }
    if (event.code === 'Space') shoot();
    keys.add(event.code);
  }

  function releaseControl(code) {
    keys.delete(code);
  }

  document.addEventListener('keydown', handleKeyDown);
  document.addEventListener('keyup', (event) => releaseControl(event.code));
  window.addEventListener('blur', () => keys.clear());

  startButton.addEventListener('click', startGame);
  restartButton.addEventListener('click', startGame);
  pauseButton.addEventListener('click', togglePause);
  canvas.addEventListener('pointerdown', (event) => {
    if (!state.running || state.paused) return;
    const bounds = canvas.getBoundingClientRect();
    const targetX = ((event.clientX - bounds.left) / bounds.width) * width;
    const targetY = ((event.clientY - bounds.top) / bounds.height) * height;
    state.ship.angle = Math.atan2(targetY - state.ship.y, targetX - state.ship.x);
    recordInput('pointer-aim');
    shoot();
    canvas.focus();
  });

  document.querySelectorAll('[data-control]').forEach((button) => {
    const code = button.dataset.control;
    const press = (event) => {
      event.preventDefault();
      recordInput(`control-${code}`);
      if (code === 'Space') shoot();
      else keys.add(code);
    };
    const release = (event) => {
      event.preventDefault();
      releaseControl(code);
    };
    button.addEventListener('pointerdown', press);
    button.addEventListener('pointerup', release);
    button.addEventListener('pointercancel', release);
    button.addEventListener('pointerleave', release);
  });

  diagnostics.ready = true;
  syncHud();
  render();
  requestAnimationFrame(frame);
})();
