'use strict';

const service = document.body.dataset.service;
const app = document.querySelector('#app');
const healthLabel = document.querySelector('#health-label');
const serviceVersion = document.querySelector('#service-version');
const clock = document.querySelector('#clock');

function escapeHtml(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;');
}

async function request(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: {
      Accept: 'application/json',
      ...(options.body ? { 'Content-Type': 'application/json' } : {}),
      ...(options.headers || {}),
    },
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
  return data;
}

function setHealth(ok, text = ok ? 'Operational' : 'Unavailable') {
  document.body.classList.toggle('is-healthy', ok);
  document.body.classList.toggle('is-unhealthy', !ok);
  healthLabel.textContent = text;
}

function errorNotice(message) {
  return `<div class="notice error" role="alert">${escapeHtml(message)}</div>`;
}

function timestamp(value) {
  if (!value) return '—';
  return new Date(value).toLocaleString([], { dateStyle: 'medium', timeStyle: 'medium' });
}

async function initializeHealth() {
  try {
    const health = await request('/health');
    setHealth(health.status === 'ok');
    serviceVersion.textContent = `v${health.version}`;
  } catch {
    setHealth(false);
  }
}

function renderDiy() {
  app.innerHTML = `
    <div class="workspace">
      <section class="control-pane">
        <p class="kicker">PROJECT INPUT</p>
        <h2>Build the foundation</h2>
        <p>Name the project and choose the starting shape. The generated files stay in your browser until you download them.</p>
        <form id="scaffold-form">
          <div class="field">
            <label for="project-name">Project name</label>
            <input id="project-name" name="name" value="My DaveAI Project" maxlength="80" required autocomplete="off">
          </div>
          <div class="field">
            <label for="template">Template</label>
            <select id="template" name="template">
              <option value="landing">Landing page</option>
              <option value="dashboard">Dashboard</option>
              <option value="api">Node API</option>
            </select>
          </div>
          <div class="button-row">
            <button class="button" type="submit">Generate project</button>
          </div>
        </form>
      </section>
      <section class="output-pane">
        <p class="kicker">GENERATED OUTPUT</p>
        <h2 id="output-title">Your files will appear here</h2>
        <div id="scaffold-output" class="empty-state">
          <div><strong>No project generated yet</strong>Use the controls to create a real multi-file scaffold.</div>
        </div>
      </section>
    </div>`;

  let currentProject = null;
  const form = document.querySelector('#scaffold-form');
  const output = document.querySelector('#scaffold-output');
  const outputTitle = document.querySelector('#output-title');

  function projectDownload(project) {
    const text = project.files.map((file) => `===== ${file.path} =====\n${file.content}`).join('\n\n');
    const blob = new Blob([text], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = `${project.slug}-scaffold.txt`;
    anchor.click();
    URL.revokeObjectURL(url);
  }

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const button = form.querySelector('button');
    button.disabled = true;
    button.textContent = 'Generating…';
    output.innerHTML = '<div class="notice">Building the scaffold…</div>';
    try {
      const values = new FormData(form);
      currentProject = await request('/api/scaffold', {
        method: 'POST',
        body: JSON.stringify({ name: values.get('name'), template: values.get('template') }),
      });
      outputTitle.textContent = currentProject.name;
      output.className = '';
      output.innerHTML = `
        <div class="metric-grid">
          <div class="metric"><strong>${currentProject.files.length}</strong><span>FILES</span></div>
          <div class="metric"><strong>${escapeHtml(currentProject.template)}</strong><span>TEMPLATE</span></div>
          <div class="metric"><strong>Ready</strong><span>STATE</span></div>
        </div>
        <div class="file-list">
          ${currentProject.files.map((file, index) => `
            <button class="file-row" type="button" data-file-index="${index}">
              <code>${escapeHtml(file.path)}</code><small>${file.content.length} bytes</small>
            </button>`).join('')}
        </div>
        <div class="button-row"><button class="button secondary" id="download-project" type="button">Download bundle</button></div>
        <pre class="code-preview" id="file-preview">${escapeHtml(currentProject.files[0].content)}</pre>`;
      output.querySelectorAll('[data-file-index]').forEach((row) => {
        row.addEventListener('click', () => {
          document.querySelector('#file-preview').textContent = currentProject.files[Number(row.dataset.fileIndex)].content;
        });
      });
      document.querySelector('#download-project').addEventListener('click', () => projectDownload(currentProject));
    } catch (error) {
      output.className = '';
      output.innerHTML = errorNotice(error.message);
    } finally {
      button.disabled = false;
      button.textContent = 'Generate project';
    }
  });
}

function checksWorkspace(options) {
  app.innerHTML = `
    <div class="workspace">
      <section class="control-pane">
        <p class="kicker">${escapeHtml(options.kicker)}</p>
        <h2>${escapeHtml(options.title)}</h2>
        <p>${escapeHtml(options.copy)}</p>
        <div class="button-row"><button class="button" id="refresh-status" type="button">Run checks</button></div>
        <p class="section-copy" id="last-check">Waiting for the first check.</p>
      </section>
      <section class="output-pane">
        <p class="kicker">LIVE RESULT</p>
        <h2 id="check-title">Checking now…</h2>
        <div id="check-output"><div class="notice">Contacting the service fabric…</div></div>
      </section>
    </div>`;
  return {
    refresh: document.querySelector('#refresh-status'),
    last: document.querySelector('#last-check'),
    title: document.querySelector('#check-title'),
    output: document.querySelector('#check-output'),
  };
}

function renderDev() {
  const ui = checksWorkspace({
    kicker: 'DEPENDENCY PROBE',
    title: 'Core development services',
    copy: 'Run a fresh server-side check against each dependency. Latency and HTTP state come from this request, not a cached demo.',
  });

  async function refresh() {
    ui.refresh.disabled = true;
    ui.refresh.textContent = 'Checking…';
    try {
      const data = await request('/api/status');
      ui.title.textContent = `${data.summary.healthy} of ${data.summary.total} healthy`;
      ui.last.textContent = `Checked ${timestamp(data.checkedAt)}`;
      ui.output.innerHTML = `
        <div class="metric-grid">
          <div class="metric"><strong>${data.summary.healthy}</strong><span>HEALTHY</span></div>
          <div class="metric"><strong>${data.summary.total}</strong><span>CHECKED</span></div>
          <div class="metric"><strong>${data.checks.reduce((sum, item) => sum + item.latencyMs, 0)}ms</strong><span>TOTAL LATENCY</span></div>
        </div>
        <div class="check-list">${data.checks.map((item) => `
          <div class="check-row">
            <div><strong>${escapeHtml(item.name)}</strong><br><small>${escapeHtml(item.url)} · ${item.status || item.error}</small></div>
            <div><span class="check-state ${item.ok ? 'ok' : ''}"></span> <small>${item.latencyMs}ms</small></div>
          </div>`).join('')}</div>`;
    } catch (error) {
      ui.title.textContent = 'Check failed';
      ui.output.innerHTML = errorNotice(error.message);
    } finally {
      ui.refresh.disabled = false;
      ui.refresh.textContent = 'Run checks';
    }
  }
  ui.refresh.addEventListener('click', refresh);
  refresh();
}

function renderStaging() {
  const ui = checksWorkspace({
    kicker: 'RELEASE READINESS',
    title: 'Production gate',
    copy: 'The gate passes only when the public site, the API, and the deployed interface fingerprint can all be verified.',
  });

  async function refresh() {
    ui.refresh.disabled = true;
    ui.refresh.textContent = 'Evaluating…';
    try {
      const data = await request('/api/status');
      ui.title.textContent = data.ready ? 'Ready to release' : 'Release is blocked';
      ui.last.textContent = `Evaluated ${timestamp(data.checkedAt)}`;
      ui.output.innerHTML = `
        <div class="notice ${data.ready ? '' : 'error'}">${data.ready ? 'Every required gate passed.' : 'At least one required gate did not pass.'}</div>
        <div class="check-list">${data.checks.map((item) => `
          <div class="check-row">
            <div><strong>${escapeHtml(item.name)}</strong><br><small>${escapeHtml(item.detail)}</small></div>
            <span class="badge ${item.ok ? '' : 'offline'}">${item.ok ? 'Pass' : 'Fail'}</span>
          </div>`).join('')}</div>
        ${data.deployedUiSha256 ? `<pre class="code-preview">SHA-256\n${escapeHtml(data.deployedUiSha256)}</pre>` : ''}`;
    } catch (error) {
      ui.title.textContent = 'Gate unavailable';
      ui.output.innerHTML = errorNotice(error.message);
    } finally {
      ui.refresh.disabled = false;
      ui.refresh.textContent = 'Run gate again';
    }
  }
  ui.refresh.addEventListener('click', refresh);
  refresh();
}

function renderFleet() {
  const ui = checksWorkspace({
    kicker: 'RUNTIME INVENTORY',
    title: 'DaveAI fleet',
    copy: 'Refresh the redacted process and container inventory. Environment variables, command lines, mounts, and addresses are intentionally excluded.',
  });

  async function refresh() {
    ui.refresh.disabled = true;
    ui.refresh.textContent = 'Refreshing…';
    try {
      const data = await request('/api/status');
      ui.title.textContent = `${data.summary.pm2Online + data.summary.containersRunning} runtimes online`;
      ui.last.textContent = `Inventory ${timestamp(data.checkedAt)}`;
      const errors = data.errors.length ? `<div class="notice error">${escapeHtml(data.errors.join(' · '))}</div>` : '';
      ui.output.innerHTML = `
        ${errors}
        <div class="metric-grid">
          <div class="metric"><strong>${data.summary.pm2Online}/${data.summary.pm2Total}</strong><span>PM2 ONLINE</span></div>
          <div class="metric"><strong>${data.summary.containersRunning}/${data.summary.containersTotal}</strong><span>CONTAINERS</span></div>
          <div class="metric"><strong>Redacted</strong><span>DATA POLICY</span></div>
        </div>
        <div class="fleet-list">
          ${data.pm2.map((item) => `
            <div class="fleet-row">
              <div><strong>${escapeHtml(item.name)}</strong><br><small>PM2 · ${item.memoryMb} MB · ${item.cpuPercent}% CPU · ${item.restarts} restarts</small></div>
              <span class="badge ${item.status === 'online' ? '' : 'offline'}">${escapeHtml(item.status)}</span>
            </div>`).join('')}
          ${data.containers.map((item) => `
            <div class="fleet-row">
              <div><strong>${escapeHtml(item.name)}</strong><br><small>${escapeHtml(item.image)} · ${escapeHtml(item.status)}</small></div>
              <span class="badge ${item.state === 'running' ? '' : 'offline'}">${escapeHtml(item.state)}</span>
            </div>`).join('')}
        </div>`;
    } catch (error) {
      ui.title.textContent = 'Inventory unavailable';
      ui.output.innerHTML = errorNotice(error.message);
    } finally {
      ui.refresh.disabled = false;
      ui.refresh.textContent = 'Refresh inventory';
    }
  }
  ui.refresh.addEventListener('click', refresh);
  refresh();
}

function renderWs() {
  app.innerHTML = `
    <div class="workspace">
      <section class="control-pane">
        <p class="kicker">SECURE SOCKET</p>
        <h2>Connection controls</h2>
        <p>A successful echo proves the browser, TLS proxy, upgrade path, and Node WebSocket service are all connected.</p>
        <div class="button-row">
          <button class="button" id="connect-socket" type="button">Connect</button>
          <button class="button danger" id="disconnect-socket" type="button" disabled>Disconnect</button>
        </div>
        <div class="field">
          <label for="socket-message">Message</label>
          <input id="socket-message" value="Hello from DaveAI" maxlength="1000">
        </div>
        <div class="button-row"><button class="button secondary" id="send-message" type="button" disabled>Send message</button></div>
      </section>
      <section class="output-pane">
        <p class="kicker">EVENT STREAM</p>
        <h2>Live exchange</h2>
        <p class="socket-indicator" id="socket-indicator">Disconnected</p>
        <div class="event-list" id="socket-events"></div>
      </section>
    </div>`;
  const connect = document.querySelector('#connect-socket');
  const disconnect = document.querySelector('#disconnect-socket');
  const sendButton = document.querySelector('#send-message');
  const messageInput = document.querySelector('#socket-message');
  const indicator = document.querySelector('#socket-indicator');
  const events = document.querySelector('#socket-events');
  let socket = null;

  function addEvent(type, content) {
    const row = document.createElement('div');
    row.className = 'event-row';
    row.innerHTML = `<div><strong>${escapeHtml(type)}</strong><br><code>${escapeHtml(content)}</code></div><small>${new Date().toLocaleTimeString()}</small>`;
    events.prepend(row);
    while (events.children.length > 12) events.lastElementChild.remove();
  }

  function setConnected(connected) {
    indicator.classList.toggle('connected', connected);
    indicator.textContent = connected ? 'Connected' : 'Disconnected';
    connect.disabled = connected;
    disconnect.disabled = !connected;
    sendButton.disabled = !connected;
  }

  connect.addEventListener('click', () => {
    const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
    socket = new WebSocket(`${protocol}//${location.host}/socket`);
    indicator.textContent = 'Connecting…';
    socket.addEventListener('open', () => {
      setConnected(true);
      addEvent('Open', 'TLS upgrade completed');
    });
    socket.addEventListener('message', (event) => {
      try {
        const payload = JSON.parse(event.data);
        addEvent(payload.type === 'echo' ? 'Echo received' : 'Server ready', payload.message || payload.service);
      } catch {
        addEvent('Message', event.data);
      }
    });
    socket.addEventListener('close', () => {
      setConnected(false);
      addEvent('Closed', 'Connection ended');
      socket = null;
    });
    socket.addEventListener('error', () => addEvent('Error', 'WebSocket connection failed'));
  });
  disconnect.addEventListener('click', () => socket?.close(1000, 'User disconnected'));
  sendButton.addEventListener('click', () => {
    if (!socket || socket.readyState !== WebSocket.OPEN) return;
    const id = crypto.randomUUID ? crypto.randomUUID() : String(Date.now());
    socket.send(JSON.stringify({ id, message: messageInput.value }));
    addEvent('Sent', messageInput.value);
  });
}

function renderHermes() {
  app.innerHTML = `
    <div class="graph-wrap">
      <canvas id="agent-canvas" aria-label="Interactive spatial map of four DaveAI agents"></canvas>
      <div class="graph-overlay">
        <div class="graph-status" id="graph-status"><span class="badge offline">Brain connecting</span></div>
        <button class="graph-control" id="rotate-agent-graph" type="button">Rotate view</button>
        <button class="graph-control" id="reset-agent-graph" type="button">Reset view</button>
      </div>
      <span class="graph-hint">Drag to rotate · scroll to zoom</span>
    </div>`;
  const canvas = document.querySelector('#agent-canvas');
  const context = canvas.getContext('2d');
  const statusOverlay = document.querySelector('#graph-status');
  let status = null;
  let rotationX = -0.18;
  let rotationY = 0.32;
  let zoom = 1;
  let dragging = false;
  let lastX = 0;
  let lastY = 0;
  let frame = 0;

  function resize() {
    const rect = canvas.getBoundingClientRect();
    const ratio = Math.min(devicePixelRatio || 1, 2);
    canvas.width = Math.round(rect.width * ratio);
    canvas.height = Math.round(rect.height * ratio);
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
  }

  function rotate([x, y, z]) {
    const cy = Math.cos(rotationY);
    const sy = Math.sin(rotationY);
    const cx = Math.cos(rotationX);
    const sx = Math.sin(rotationX);
    const rx = x * cy - z * sy;
    const rz = x * sy + z * cy;
    const ry = y * cx - rz * sx;
    const rz2 = y * sx + rz * cx;
    return [rx, ry, rz2];
  }

  function project(point, width, height) {
    const [x, y, z] = rotate(point);
    const perspective = 3.8 / (4.8 + z);
    const scale = Math.min(width, height) * 0.27 * perspective * zoom;
    return {
      x: width / 2 + x * scale,
      y: height / 2 + y * scale,
      z,
      scale: perspective,
    };
  }

  function draw() {
    frame = requestAnimationFrame(draw);
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    context.clearRect(0, 0, width, height);
    if (!status) return;
    const center = project([0, 0, 0], width, height);
    const points = status.agents.map((agent) => ({ agent, ...project(agent.position, width, height) }));
    context.lineWidth = 1;
    for (const point of points) {
      const gradient = context.createLinearGradient(center.x, center.y, point.x, point.y);
      gradient.addColorStop(0, 'rgba(168,120,255,.62)');
      gradient.addColorStop(1, point.agent.status === 'online' ? 'rgba(143,240,184,.55)' : 'rgba(255,136,155,.38)');
      context.strokeStyle = gradient;
      context.beginPath();
      context.moveTo(center.x, center.y);
      context.lineTo(point.x, point.y);
      context.stroke();
    }
    context.shadowBlur = 24;
    context.shadowColor = 'rgba(168,120,255,.62)';
    context.fillStyle = '#b88aff';
    context.beginPath();
    context.arc(center.x, center.y, 17, 0, Math.PI * 2);
    context.fill();
    context.shadowBlur = 0;
    context.fillStyle = '#f8f4ff';
    context.font = '700 12px Inter, system-ui';
    context.textAlign = 'center';
    context.fillText('BRAIN', center.x, center.y + 36);
    points.sort((a, b) => a.z - b.z).forEach((point) => {
      const online = point.agent.status === 'online';
      const radius = 13 + point.scale * 6;
      context.shadowBlur = 18;
      context.shadowColor = online ? 'rgba(143,240,184,.52)' : 'rgba(255,136,155,.4)';
      context.fillStyle = online ? '#8ff0b8' : '#ff889b';
      context.beginPath();
      context.arc(point.x, point.y, radius, 0, Math.PI * 2);
      context.fill();
      context.shadowBlur = 0;
      context.fillStyle = '#f8f4ff';
      context.font = '650 13px Inter, system-ui';
      context.textAlign = 'center';
      context.fillText(point.agent.label, point.x, point.y + radius + 19);
      context.fillStyle = '#a99eb6';
      context.font = '11px Inter, system-ui';
      context.fillText(point.agent.focus, point.x, point.y + radius + 35);
    });
  }

  canvas.addEventListener('pointerdown', (event) => {
    dragging = true;
    lastX = event.clientX;
    lastY = event.clientY;
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener('pointermove', (event) => {
    if (!dragging) return;
    rotationY += (event.clientX - lastX) * 0.008;
    rotationX += (event.clientY - lastY) * 0.008;
    lastX = event.clientX;
    lastY = event.clientY;
  });
  canvas.addEventListener('pointerup', () => { dragging = false; });
  canvas.addEventListener('wheel', (event) => {
    event.preventDefault();
    zoom = Math.max(0.72, Math.min(1.7, zoom - event.deltaY * 0.001));
  }, { passive: false });
  document.querySelector('#rotate-agent-graph').addEventListener('click', () => {
    rotationY += 0.55;
    rotationX = Math.max(-0.7, Math.min(0.7, rotationX - 0.08));
  });
  document.querySelector('#reset-agent-graph').addEventListener('click', () => {
    rotationX = -0.18;
    rotationY = 0.32;
    zoom = 1;
  });
  window.addEventListener('resize', resize);

  async function refresh() {
    try {
      status = await request('/api/status');
      const online = status.agents.filter((agent) => agent.status === 'online').length;
      statusOverlay.innerHTML = `
        <span class="badge ${status.brain.online ? '' : 'offline'}">Brain ${status.brain.online ? 'online' : 'offline'}</span>
        <span class="badge ${online === status.agents.length ? '' : 'offline'}">${online}/${status.agents.length} agents</span>
        <span class="badge">${status.brain.tools} tools</span>`;
      setHealth(status.brain.online, status.brain.online ? 'Brain connected' : 'Brain unavailable');
    } catch (error) {
      statusOverlay.innerHTML = `<span class="badge offline">${escapeHtml(error.message)}</span>`;
    }
  }
  resize();
  draw();
  refresh();
  const refreshTimer = setInterval(refresh, 15000);
  window.addEventListener('pagehide', () => {
    cancelAnimationFrame(frame);
    clearInterval(refreshTimer);
  }, { once: true });
}

const renderers = {
  diy: renderDiy,
  dev: renderDev,
  staging: renderStaging,
  fleet: renderFleet,
  ws: renderWs,
  hermes3d: renderHermes,
};

clock.textContent = new Date().toLocaleTimeString();
setInterval(() => {
  clock.textContent = new Date().toLocaleTimeString();
}, 1000);

initializeHealth();
(renderers[service] || renderDiy)();
