#!/usr/bin/env bash
set +e

echo "=== brain_alice.py LLM wiring (no secret values) ==="
grep -nE 'LITELLM_URL|base_url|api_base|api_key|HEAVY_MODEL|FAST_MODEL|litellm|openai|OpenAI|anthropic' \
  /opt/agent-brain/brain_alice.py 2>/dev/null \
  | grep -ivE 'sk-[A-Za-z0-9]{10}|key\s*=\s*\"[A-Za-z0-9]{10}' \
  | head -40

echo ""
echo "=== LiteLLM listening ports ==="
ss -tlnp 2>/dev/null | grep -E ':(4000|8000|8080|1234|11434)' || echo "none on common LiteLLM ports"

echo ""
echo "=== LITELLM_URL value (host+port only, path stripped) ==="
raw=$(sed -nE 's#^LITELLM_URL=(.*)#\1#p' /opt/agent-brain/.env | head -1)
# print scheme + host + port only — no path, no key
python3 -c "from urllib.parse import urlparse; u=urlparse('$raw'); print(u.scheme+'://'+u.netloc)" 2>/dev/null || echo "$raw" | cut -d'/' -f1-3

echo ""
echo "=== HEAVY_MODEL / FAST_MODEL / VISION_MODEL names (not keys) ==="
for v in HEAVY_MODEL FAST_MODEL VISION_MODEL; do
  val=$(sed -nE "s/^$v=(.*)/\1/p" /opt/agent-brain/.env | head -1)
  echo "  $v=$val"
done
