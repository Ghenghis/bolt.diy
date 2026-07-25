"""Verify DaveAI DB API authorization without exposing credentials or tokens."""

import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from brain_db import get_db
from brain_users import _make_token


BASE_URL = "http://127.0.0.1:8888/db"


def request_json(path: str, token: str, method: str = "GET", body=None):
    payload = None if body is None else json.dumps(body).encode()
    request = Request(
        BASE_URL + path,
        data=payload,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urlopen(request, timeout=12) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        return error.code, None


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
maximum_user_id = database.execute(
    "SELECT COALESCE(MAX(id), 0) AS maximum_user_id FROM users"
).fetchone()["maximum_user_id"]
database.close()

if admin is None:
    raise SystemExit("db_security_check=failed reason=no-admin-user")

admin_token = _make_token(
    admin["id"],
    admin["email"],
    admin["role"],
    admin["display_name"] or "",
)
synthetic_user_id = maximum_user_id + 200_000
user_token = _make_token(
    synthetic_user_id,
    "db-boundary-check@invalid.example",
    "user",
    "DB Boundary Check",
)

normal_checks = {
    "users": request_json("/users", user_token)[0],
    "dashboard": request_json("/dashboard", user_token)[0],
    "vps": request_json("/vps-stats", user_token)[0],
    "sessions": request_json("/sessions/active", user_token)[0],
    "logs": request_json("/logs/agent-brain", user_token)[0],
    "query": request_json(
        "/query", user_token, method="POST", body={"sql": "SELECT 1"}
    )[0],
}
chat_status, chat_rows = request_json("/chat/fallback", user_token)
normal_checks["chat"] = chat_status
normal_checks["chat_scoped"] = (
    chat_status == 200
    and isinstance(chat_rows, list)
    and all(row.get("user_id") == synthetic_user_id for row in chat_rows)
)

admin_checks = {
    "users": request_json("/users", admin_token)[0],
    "dashboard": request_json("/dashboard", admin_token)[0],
    "sessions": request_json("/sessions/active", admin_token)[0],
    "logs": request_json("/logs/agent-brain", admin_token)[0],
    "query": request_json(
        "/query", admin_token, method="POST", body={"sql": "SELECT 1 AS ok"}
    )[0],
}
admin_vps_status, admin_vps = request_json("/vps-stats", admin_token)
admin_checks["vps"] = admin_vps_status
services = admin_vps.get("services", []) if isinstance(admin_vps, dict) else []
admin_checks["service_shape"] = bool(services) and all(
    all(key in service for key in ("memory_mb", "uptime_ms", "restarts"))
    for service in services
)

print("normal=" + json.dumps(normal_checks, sort_keys=True))
print("admin=" + json.dumps(admin_checks, sort_keys=True))

expected_normal = {
    "users": 403,
    "dashboard": 200,
    "vps": 403,
    "sessions": 403,
    "logs": 403,
    "query": 403,
    "chat": 200,
    "chat_scoped": True,
}
expected_admin = {
    "users": 200,
    "dashboard": 200,
    "sessions": 200,
    "logs": 200,
    "query": 200,
    "vps": 200,
    "service_shape": True,
}

if normal_checks != expected_normal or admin_checks != expected_admin:
    raise SystemExit(1)
