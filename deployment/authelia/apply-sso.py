#!/usr/bin/env python3
"""Apply (or remove) Authelia forward-auth on nginx site configs.

Reliable text transform (no sed guesswork):
  * adds `include authelia-location.conf;` after each `ssl_certificate_key` line
    (guarantees it lands inside the HTTPS server block)
  * adds `include authelia-authrequest.conf;` after each `location / {` line
  * skips files already protected and files with no SSL block
  * always writes a timestamped .bak before changing anything

Usage:
  apply-sso.py protect <config> [<config> ...]
  apply-sso.py status  <config> [<config> ...]
"""
import sys
import os
import shutil
import datetime
import re

# Backups MUST live outside nginx's include path (sites-enabled/*) so nginx
# never tries to load a *.bak file as a real server block.
BACKUP_DIR = "/opt/authelia/nginx-backups"

LOC_INCLUDE = (
    "\n    # --- Authelia SSO internal endpoint ---\n"
    "    include /etc/nginx/snippets/authelia-location.conf;\n"
)
AUTHREQ_INCLUDE = (
    "\n        # --- Authelia SSO guard ---\n"
    "        include /etc/nginx/snippets/authelia-authrequest.conf;\n"
)

LOCATION_ROOT_RE = re.compile(r"^\s*location\s+/\s*\{\s*$")


def is_protected(content: str) -> bool:
    return "authelia-authrequest.conf" in content or "authelia-location.conf" in content


def protect(path: str) -> bool:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            content = fh.read()
    except FileNotFoundError:
        print(f"MISS  {path}")
        return False

    if is_protected(content):
        print(f"SKIP  {path} (already protected)")
        return True
    if "ssl_certificate_key" not in content:
        print(f"SKIP  {path} (no HTTPS server block)")
        return True
    if not any(LOCATION_ROOT_RE.match(ln) for ln in content.splitlines()):
        print(f"SKIP  {path} (no 'location /' block to guard)")
        return True

    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    os.makedirs(BACKUP_DIR, exist_ok=True)
    safe = os.path.realpath(path).replace("/", "_").lstrip("_")
    backup = f"{BACKUP_DIR}/{safe}.bak.sso-{ts}"
    shutil.copy2(path, backup)

    out = []
    for line in content.splitlines(keepends=True):
        out.append(line)
        stripped = line.strip()
        if stripped.startswith("ssl_certificate_key"):
            out.append(LOC_INCLUDE)
        elif LOCATION_ROOT_RE.match(line):
            out.append(AUTHREQ_INCLUDE)

    with open(path, "w", encoding="utf-8") as fh:
        fh.write("".join(out))
    print(f"OK    {path} (backup: {backup})")
    return True


def status(path: str) -> bool:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            content = fh.read()
    except FileNotFoundError:
        print(f"MISS      {path}")
        return False
    print(f"{'PROTECTED' if is_protected(content) else 'OPEN     '} {path}")
    return True


def main() -> int:
    if len(sys.argv) < 3 or sys.argv[1] not in ("protect", "status"):
        print(__doc__)
        return 2
    action = sys.argv[1]
    fn = protect if action == "protect" else status
    ok = True
    for path in sys.argv[2:]:
        ok = fn(path) and ok
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
