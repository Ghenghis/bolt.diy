#!/usr/bin/env bash
# install-openhands-venv.sh
# Install openhands 1.16.0 (latest PyPI, no PyInstaller bug) in a venv.
# Then update the PM2 start script to use the venv binary.
set -euo pipefail

VENV="/opt/openhands-venv"
OH_BIN="$VENV/bin/openhands"

echo "==> [1/4] Create venv at $VENV"
python3 -m venv "$VENV"
"$VENV/bin/pip" install --upgrade pip --quiet

echo "==> [2/4] Install openhands==1.16.0"
"$VENV/bin/pip" install "openhands==1.16.0" --quiet
echo "    Installed: $("$OH_BIN" --version 2>&1 | grep -i 'openhands\|version' | head -3)"

echo "==> [3/4] Update start-openhands-web.sh to use venv"
cat > /usr/local/bin/start-openhands-web.sh <<SCRIPT
#!/usr/bin/env bash
export OPENHANDS_SUPPRESS_BANNER=1
echo "[\$(date)] Starting openhands web (venv 1.16.0) --host 127.0.0.1 --port 3333"
exec $OH_BIN web --host 127.0.0.1 --port 3333
SCRIPT
chmod +x /usr/local/bin/start-openhands-web.sh
echo "    Updated wrapper script"

echo "==> [4/4] Restart PM2 openhands-web"
pm2 delete openhands-web 2>/dev/null || true
pm2 start /usr/local/bin/start-openhands-web.sh \
  --name openhands-web \
  --restart-delay 15000 \
  --max-restarts 5
pm2 save

echo ""
echo "Waiting 15s for process to start..."
sleep 15
pm2 list | grep openhands
ss -tlnp | grep 3333 && echo "PORT 3333 UP" || echo "Port 3333 not yet up — check: pm2 logs openhands-web"
