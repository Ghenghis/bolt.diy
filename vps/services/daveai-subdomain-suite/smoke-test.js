'use strict';

const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const path = require('node:path');

const port = 13300;
const child = spawn(process.execPath, ['server.js'], {
  cwd: __dirname,
  env: { ...process.env, SERVICE_ID: 'diy', PORT: String(port) },
  stdio: ['ignore', 'pipe', 'pipe'],
});

let stderr = '';
child.stderr.on('data', (chunk) => { stderr += chunk.toString(); });

async function waitForServer() {
  for (let attempt = 0; attempt < 30; attempt += 1) {
    try {
      const response = await fetch(`http://127.0.0.1:${port}/health`);
      if (response.ok) return;
    } catch {
      // The child may still be binding its port.
    }
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
  throw new Error(`Server did not become ready. ${stderr}`);
}

async function run() {
  try {
    await waitForServer();
    const healthResponse = await fetch(`http://127.0.0.1:${port}/health`);
    const health = await healthResponse.json();
    assert.equal(healthResponse.status, 200);
    assert.equal(health.status, 'ok');
    assert.equal(health.service, 'diy');

    const rootResponse = await fetch(`http://127.0.0.1:${port}/`);
    const root = await rootResponse.text();
    assert.equal(rootResponse.status, 200);
    assert.match(root, /Start a real project/);
    assert.doesNotMatch(root, /__TITLE__|__DESCRIPTION__|__SERVICE__|__NAME__/);

    const scaffoldResponse = await fetch(`http://127.0.0.1:${port}/api/scaffold`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: 'Proof Project', template: 'dashboard' }),
    });
    const scaffold = await scaffoldResponse.json();
    assert.equal(scaffoldResponse.status, 201);
    assert.equal(scaffold.slug, 'proof-project');
    assert.equal(scaffold.template, 'dashboard');
    assert.equal(scaffold.files.length, 5);
    assert.ok(scaffold.files.some((file) => file.path === 'index.html'));

    const invalidResponse = await fetch(`http://127.0.0.1:${port}/api/scaffold`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: '---', template: 'landing' }),
    });
    assert.equal(invalidResponse.status, 400);

    process.stdout.write(JSON.stringify({
      health: health.status,
      service: health.service,
      root: rootResponse.status,
      scaffold: { slug: scaffold.slug, template: scaffold.template, files: scaffold.files.length },
      invalidInput: invalidResponse.status,
    }, null, 2));
    process.stdout.write('\n');
  } finally {
    child.kill('SIGTERM');
  }
}

run().catch((error) => {
  child.kill('SIGTERM');
  process.stderr.write(`${error.stack}\n`);
  process.exitCode = 1;
});
