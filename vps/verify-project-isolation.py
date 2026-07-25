"""Read-only verification for DaveAI's authenticated project registry."""

import json
from urllib.request import Request, urlopen

from brain_db import get_db
from brain_users import _make_token


def get_projects(token: str) -> tuple[int, list[dict]]:
    request = Request(
        "http://127.0.0.1:8888/db/projects",
        headers={"Authorization": f"Bearer {token}"},
    )
    with urlopen(request, timeout=10) as response:
        return response.status, json.load(response)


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
    raise SystemExit("admin_check=failed reason=no-admin-user")

admin_token = _make_token(
    admin["id"],
    admin["email"],
    admin["role"],
    admin["display_name"] or "",
)
admin_status, admin_projects = get_projects(admin_token)
e2e_visible = any(
    project.get("name") == "DaveAI E2E User Journey 20260724"
    for project in admin_projects
)

synthetic_user_id = maximum_user_id + 100_000
user_token = _make_token(
    synthetic_user_id,
    "isolation-check@invalid.example",
    "user",
    "Isolation Check",
)
user_status, user_projects = get_projects(user_token)
user_scoped = all(
    project.get("user_id") == synthetic_user_id for project in user_projects
)

print(
    "admin_status={} admin_project_count={} e2e_visible={}".format(
        admin_status,
        len(admin_projects),
        str(e2e_visible).lower(),
    )
)
print(
    "user_status={} user_project_count={} user_scoped={}".format(
        user_status,
        len(user_projects),
        str(user_scoped).lower(),
    )
)

if admin_status != 200 or not e2e_visible:
    raise SystemExit(1)
if user_status != 200 or not user_scoped or user_projects:
    raise SystemExit(1)
