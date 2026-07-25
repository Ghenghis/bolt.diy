#!/usr/bin/env bash
# start-openhands-web.sh
# Wrapper for PM2: cleans stale PyInstaller temp dirs before launching openhands web.
# PM2 uses this as the startup script so restarts don't leave orphaned _MEI dirs.
set -euo pipefail

export OPENHANDS_SUPPRESS_BANNER=1

echo "[$(date)] Cleaning stale PyInstaller /tmp/_MEI* dirs..."
find /tmp -maxdepth 1 -name '_MEI*' -type d -mmin +5 -exec rm -rf {} + 2>/dev/null || true

echo "[$(date)] Starting openhands web --host 127.0.0.1 --port 3333"
exec openhands web --host 127.0.0.1 --port 3333
