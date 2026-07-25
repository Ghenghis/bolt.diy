"""Print non-sensitive response shapes consumed by the DaveAI admin dashboard."""

import json
from urllib.request import Request, urlopen

from brain_db import get_db
from brain_users import _make_token


def get_json(path: str, token: str):
    request = Request(
        f"http://127.0.0.1:8888/db{path}",
        headers={"Authorization": f"Bearer {token}"},
    )
    with urlopen(request, timeout=10) as response:
        return json.load(response)


database = get_db()
admin = database.execute(
    """
    SELECT id, email, role, display_name
    FROM users
    WHERE role='admin'
    ORDER BY id
    LIMIT 1
    """
).fetchone()
database.close()

if admin is None:
    raise SystemExit("admin_shape_check=failed reason=no-admin-user")

token = _make_token(
    admin["id"],
    admin["email"],
    admin["role"],
    admin["display_name"] or "",
)
vps = get_json("/vps-stats", token)
sessions = get_json("/sessions/active", token)
dashboard = get_json("/dashboard", token)

service_sample = (vps.get("services") or [{}])[0]
if isinstance(sessions, list):
    session_shape = {
        "container": "list",
        "count": len(sessions),
        "item_keys": sorted((sessions[0] if sessions else {}).keys()),
    }
else:
    session_shape = {
        "container": type(sessions).__name__,
        "keys": sorted(sessions.keys()),
        "count": sessions.get("count"),
        "item_keys": sorted(
            ((sessions.get("sessions") or [{}])[0]).keys()
        ),
    }

print("vps_keys=" + ",".join(sorted(vps.keys())))
print("service_keys=" + ",".join(sorted(service_sample.keys())))
print("session_shape=" + json.dumps(session_shape, sort_keys=True))
print("dashboard_keys=" + ",".join(sorted(dashboard.keys())))
