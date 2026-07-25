#!/usr/bin/env bash
# Print LLM-related config VAR NAMES / JSON keys only — NEVER values.
set +e

echo "=== /opt/agent-brain/.env variable names ==="
sed -nE 's/^([A-Za-z_][A-Za-z0-9_]*)=.*/\1/p' /opt/agent-brain/.env 2>/dev/null | sort -u

echo ""
echo "=== /opt/agent-brain/keyvault.json keys ==="
python3 - <<'PY' 2>/dev/null || echo "(could not parse keyvault.json)"
import json
try:
    d = json.load(open("/opt/agent-brain/keyvault.json"))
    for k in (d.keys() if isinstance(d, dict) else []):
        print(k)
except Exception as e:
    print("(error)")
PY

echo ""
echo "=== which LLM vars are SET (value masked) ==="
for v in LLM_API_KEY LLM_MODEL LLM_BASE_URL OPENAI_API_KEY OPENAI_BASE_URL MINIMAX_API_KEY MINIMAX_GROUP_ID DEEPSEEK_API_KEY ANTHROPIC_API_KEY MODEL_NAME; do
  val="$(sed -nE "s/^$v=(.*)/\1/p" /opt/agent-brain/.env 2>/dev/null | head -1)"
  if [ -n "$val" ]; then echo "  $v = <set>"; fi
done
