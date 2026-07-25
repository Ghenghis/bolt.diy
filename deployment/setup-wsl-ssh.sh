#!/usr/bin/env bash
# Sync the proven Windows SSH keys into WSL so `bash` deploy scripts can
# authenticate to the VPS (same keys PowerShell ssh/scp already uses).
#
# WHY: bash runs under WSL and reads ~/.ssh (/home/<user>/.ssh), NOT the
# Windows C:\Users\<user>\.ssh keys. Without this, WSL ssh = "Permission denied".
#
# Safe to re-run. Backs up any existing WSL id_ed25519 first.
# Contains NO secrets — it only copies key files by path and fixes perms.
set -euo pipefail

WIN_SSH="/mnt/c/Users/Admin/.ssh"
WSL_SSH="$HOME/.ssh"
VPS="root@187.77.30.206"

echo "==> [1/5] Ensure $WSL_SSH (mode 700)"
install -d -m 700 "$WSL_SSH"

echo "==> [2/5] Back up existing WSL keys (if any)"
ts="$(date +%Y%m%d-%H%M%S)"
for k in id_ed25519 id_rsa; do
  if [ -f "$WSL_SSH/$k" ]; then
    cp -f "$WSL_SSH/$k" "$WSL_SSH/$k.wslbak-$ts"
    echo "    backed up $k -> $k.wslbak-$ts"
  fi
done

echo "==> [3/5] Copy proven Windows keys + config"
if [ ! -d "$WIN_SSH" ]; then
  echo "ERROR: $WIN_SSH not found. Adjust WIN_SSH in this script." >&2
  exit 1
fi
for f in id_ed25519 id_ed25519.pub id_rsa id_rsa.pub config known_hosts known_hosts_vps; do
  if [ -f "$WIN_SSH/$f" ]; then
    cp -f "$WIN_SSH/$f" "$WSL_SSH/$f"
    echo "    copied $f"
  fi
done

echo "==> [4/5] Fix permissions + strip CRLF from config"
chmod 700 "$WSL_SSH"
chmod 600 "$WSL_SSH/id_ed25519" "$WSL_SSH/id_rsa" "$WSL_SSH/config" 2>/dev/null || true
chmod 644 "$WSL_SSH"/*.pub "$WSL_SSH"/known_hosts* 2>/dev/null || true
# Windows configs often have CRLF which breaks OpenSSH parsing.
[ -f "$WSL_SSH/config" ] && sed -i 's/\r$//' "$WSL_SSH/config"

echo "==> [5/5] Verify VPS auth from WSL"
if ssh -o BatchMode=yes -o ConnectTimeout=8 "$VPS" 'echo WSL_OK; hostname'; then
  echo "DONE — WSL can now authenticate to the VPS."
else
  echo "VERIFY FAILED — check that the Windows key is authorized on the VPS." >&2
  exit 1
fi
