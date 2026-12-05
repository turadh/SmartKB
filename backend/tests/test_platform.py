"""Admin platform: users, grants, notices, settings, and export."""

from tests.support import Api, add_user, auth_header

PASSWORD = "password12"


def test_agent_cannot_open_user_admin(api: Api) -> None:
    token = add_user(api.factory, "agent@example.com", "agent")
    response = api.client.get("/admin/users", headers=auth_header(token))
    assert response.status_code == 403


def test_disable_and_password_reset_invalidate_the_session(api: Api) -> None:
    admin = add_user(api.factory, "admin@example.com", "admin")
    created = api.client.post(
        "/admin/users",
        headers=auth_header(admin),
        json={"email": "staff@example.com", "password": PASSWORD, "role": "agent"},
    )
    assert created.status_code == 201
    login = api.client.post("/auth/login", json={"email": "staff@example.com", "password": PASSWORD})
    staff = login.json()["access_token"]
    assert api.client.get("/auth/me", headers=auth_header(staff)).status_code == 200

    disabled = api.client.patch(
        f"/admin/users/{created.json()['id']}",
        headers=auth_header(admin),
        json={"disabled": True},
    )
    assert disabled.status_code == 200
    assert api.client.get("/auth/me", headers=auth_header(staff)).status_code == 401

    enabled = api.client.patch(
        f"/admin/users/{created.json()['id']}",
        headers=auth_header(admin),
        json={"disabled": False},
    )
    assert enabled.status_code == 200
    fresh = api.client.post("/auth/login", json={"email": "staff@example.com", "password": PASSWORD})
    current = fresh.json()["access_token"]
    reset = api.client.post(
        f"/admin/users/{created.json()['id']}/password",
        headers=auth_header(admin),
        json={"password": "newpass12"},
    )
    assert reset.status_code == 200
    assert api.client.get("/auth/me", headers=auth_header(current)).status_code == 401
    again = api.client.post("/auth/login", json={"email": "staff@example.com", "password": "newpass12"})
    assert again.status_code == 200


def test_limited_user_only_sees_granted_libraries(api: Api) -> None:
    admin = add_user(api.factory, "admin@example.com", "admin")
    first = api.client.post("/knowledge-bases", headers=auth_header(admin), json={"name": "可见"})
    api.client.post("/knowledge-bases", headers=auth_header(admin), json={"name": "隐藏"})
    created = api.client.post(
        "/admin/users",
        headers=auth_header(admin),
        json={"email": "limited@example.com", "password": PASSWORD, "role": "agent", "access_limited": True},
    )
    user_id = created.json()["id"]
    grant = api.client.post(
        f"/admin/users/{user_id}/grants",
        headers=auth_header(admin),
        json={"knowledge_base_id": first.json()["id"], "can_download": True},
    )
    assert grant.status_code == 201
    token = api.client.post("/auth/login", json={"email": "limited@example.com", "password": PASSWORD}).json()["access_token"]
    listed = api.client.get("/knowledge-bases", headers=auth_header(token))
    assert [item["name"] for item in listed.json()] == ["可见"]

    notices = api.client.get("/notifications", headers=auth_header(token))
    assert notices.status_code == 200
    assert notices.json()["unread"] >= 1
    other = add_user(api.factory, "other@example.com", "agent")
    hidden = api.client.get("/notifications", headers=auth_header(other))
    assert hidden.json()["items"] == []


def test_export_users_omits_password_hash(api: Api) -> None:
    admin = add_user(api.factory, "admin@example.com", "admin")
    response = api.client.get("/admin/exports/users", headers=auth_header(admin))
    assert response.status_code == 200
    assert "password" not in response.text
    assert "admin@example.com" in response.text


def test_backup_is_marked_files_only(api: Api) -> None:
    admin = add_user(api.factory, "admin@example.com", "admin")
    created = api.client.post("/admin/backups", headers=auth_header(admin))
    assert created.status_code == 201
    assert created.json()["status"] == "files_only"
    assert "pg_dump" in created.json()["detail"]


def test_overview_uses_real_counts(api: Api) -> None:
    admin = add_user(api.factory, "admin@example.com", "admin")
    body = api.client.get("/admin/overview", headers=auth_header(admin)).json()
    assert body["knowledge_bases"] == 0
    assert body["documents"] == 0
    assert body["answers"] == 0
    assert body["celery"] == "未接入"
    assert len(body["trend"]) == 7
