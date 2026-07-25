#!/usr/bin/env bash
# run-openhands-docker.sh
# Deploy OpenHands via the official Docker image (production method).
# Docs: https://docs.openhands.dev/openhands/usage/run-openhands/local-setup
# Uses local LiteLLM proxy — no new secrets needed.
set -euo pipefail

CONTAINER_NAME="openhands-app"
HOST_PORT=3333           # Nginx proxies this → openhands.daveai.tech
INNER_PORT=3000          # OpenHands listens on 3000 inside container
SETTINGS_DIR="$HOME/.openhands"
IMAGE="docker.openhands.dev/openhands/openhands:1.7"
AGENT_SERVER_IMAGE="ghcr.io/openhands/agent-server"
AGENT_SERVER_TAG="1.19.1-python"

echo "==> [1/5] Stop PM2 venv process (if running)"
pm2 stop openhands-web 2>/dev/null || true
pm2 delete openhands-web 2>/dev/null || true
echo "    PM2 process removed"

echo ""
echo "==> [2/5] Ensure ~/.openhands/settings.json exists (LiteLLM proxy)"
mkdir -p "$SETTINGS_DIR"
# Write settings only if not present or if missing llm key
if ! grep -q '"llm"' "$SETTINGS_DIR/settings.json" 2>/dev/null; then
cat > "$SETTINGS_DIR/settings.json" <<'EOF'
{
  "llm": {
    "provider": "openai",
    "model": "openai/deepseek-chat",
    "base_url": "http://host.docker.internal:4000",
    "api_key": "litellm-local",
    "temperature": 0.0,
    "max_tokens": 8192
  },
  "agent": {
    "name": "CodeActAgent"
  },
  "sandbox": {
    "timeout": 120
  }
}
EOF
  echo "    Written: $SETTINGS_DIR/settings.json"
else
  # Update base_url to use host.docker.internal (needed from inside Docker)
  python3 -c "
import json, sys
with open('$SETTINGS_DIR/settings.json') as f:
    s = json.load(f)
s.setdefault('llm', {})['base_url'] = 'http://host.docker.internal:4000'
with open('$SETTINGS_DIR/settings.json', 'w') as f:
    json.dump(s, f, indent=2)
print('    Updated base_url to host.docker.internal:4000')
"
fi

echo ""
echo "==> [3/5] Remove old container if exists"
docker rm -f "$CONTAINER_NAME" 2>/dev/null || true

echo ""
echo "==> [4/5] Pull + run OpenHands Docker container"
docker run -d \
  --name "$CONTAINER_NAME" \
  --restart unless-stopped \
  -e AGENT_SERVER_IMAGE_REPOSITORY="$AGENT_SERVER_IMAGE" \
  -e AGENT_SERVER_IMAGE_TAG="$AGENT_SERVER_TAG" \
  -e LOG_ALL_EVENTS=true \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v "$SETTINGS_DIR":/.openhands \
  -p "127.0.0.1:${HOST_PORT}:${INNER_PORT}" \
  --add-host host.docker.internal:host-gateway \
  "$IMAGE"

echo "    Container started: $CONTAINER_NAME"

echo ""
echo "==> [5/5] Wait for port $HOST_PORT to come up (up to 60s)..."
for i in $(seq 1 12); do
  sleep 5
  if ss -tlnp | grep -q ":$HOST_PORT"; then
    echo "    PORT $HOST_PORT UP after $((i*5))s"
    break
  fi
  echo "    ...waiting ($((i*5))s)"
done

echo ""
echo "=== Container status ==="
docker ps | grep openhands || echo "Check: docker logs $CONTAINER_NAME"
ss -tlnp | grep "$HOST_PORT" || echo "Port $HOST_PORT not yet bound — check: docker logs $CONTAINER_NAME"

echo ""
echo "==================================================================="
echo "  OpenHands Web GUI: https://openhands.daveai.tech"
echo "  Local test:        curl http://127.0.0.1:$HOST_PORT/"
echo "  Logs:              docker logs -f $CONTAINER_NAME"
echo "  LLM:               LiteLLM proxy (host.docker.internal:4000)"
echo "==================================================================="
