import logging
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import main, users

PASSWORD = "Correct-Horse-Battery-1!"


@pytest.fixture
def client(tmp_path, monkeypatch):
    database_path = tmp_path / "users.db"
    monkeypatch.setattr(main, "DATABASE_PATH", database_path)
    monkeypatch.setattr(users, "DATABASE_PATH", database_path)
    with TestClient(main.app) as test_client:
        yield test_client


def csrf_headers(client: TestClient) -> dict[str, str]:
    response = client.get("/api/auth/csrf")
    assert response.status_code == 200
    return {"X-CSRF-Token": response.json()["csrf_token"]}


def register(client: TestClient, email: str = "ana@example.com"):
    return client.post(
        "/api/auth/register",
        headers=csrf_headers(client),
        json={"name": "Ana Pérez", "email": email, "password": PASSWORD},
    )


def login(client: TestClient, email: str = "ana@example.com"):
    return client.post(
        "/api/auth/login",
        headers=csrf_headers(client),
        json={"email": email, "password": PASSWORD},
    )


def test_register_hashes_password_and_never_returns_it(client):
    response = register(client)

    assert response.status_code == 201
    assert response.json()["email"] == "ana@example.com"
    assert "password" not in response.json()
    assert "password_hash" not in response.json()
    cookie = response.headers["set-cookie"]
    assert "clima_session=" in cookie
    assert "httponly" in cookie.lower()
    assert "max-age=28800" in cookie.lower()

    connection = sqlite3.connect(users.DATABASE_PATH)
    try:
        cursor = connection.cursor()
        cursor.execute("SELECT password_hash FROM users WHERE email = ?", ("ana@example.com",))
        stored_hash = cursor.fetchone()[0]
    finally:
        connection.close()
    assert stored_hash != PASSWORD
    assert stored_hash.startswith("$2b$")


def test_register_validates_password_and_rejects_duplicate_email(client):
    response = client.post(
        "/api/auth/register",
        headers=csrf_headers(client),
        json={"name": "Ana", "email": "ana@example.com", "password": "short"},
    )
    assert response.status_code == 422

    assert register(client).status_code == 201
    duplicate = register(client, email="ANA@example.com")
    assert duplicate.status_code == 409


def test_login_rejects_invalid_credentials_and_logout_expires_session(client):
    assert register(client).status_code == 201

    wrong_password = client.post(
        "/api/auth/login",
        headers=csrf_headers(client),
        json={"email": "ana@example.com", "password": "Wrong-password-123!"},
    )
    assert wrong_password.status_code == 401

    response = login(client)
    assert response.status_code == 200
    assert response.json()["email"] == "ana@example.com"
    assert client.get("/api/auth/me").status_code == 200
    replayed_cookie = client.cookies.get("clima_session")

    logout_response = client.post(
        "/api/auth/logout",
        headers=csrf_headers(client),
    )
    assert logout_response.status_code == 204
    assert client.get("/api/auth/me").status_code == 401

    with TestClient(main.app) as replay_client:
        replay_client.cookies.set("clima_session", replayed_cookie)
        assert replay_client.get("/api/auth/me").status_code == 401


def test_user_crud_requires_authentication_and_returns_correct_statuses(client):
    assert client.get("/api/users").status_code == 401
    assert client.get("/api/users/1").status_code == 401
    assert client.post(
        "/api/users",
        json={"name": "Blocked", "email": "blocked@example.com", "password": PASSWORD},
    ).status_code == 401

    assert register(client).status_code == 201
    assert login(client).status_code == 200

    headers = csrf_headers(client)
    created = client.post(
        "/api/users",
        headers=headers,
        json={"name": "Luis", "email": "luis@example.com", "password": PASSWORD},
    )
    assert created.status_code == 201
    user_id = created.json()["id"]
    assert "password" not in created.json()

    listing = client.get("/api/users")
    assert listing.status_code == 200
    assert len(listing.json()) == 2
    assert client.get(f"/api/users/{user_id}").json()["name"] == "Luis"

    updated = client.put(
        f"/api/users/{user_id}",
        headers=csrf_headers(client),
        json={"name": "Luis Actualizado", "email": "luis.nuevo@example.com"},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Luis Actualizado"

    conflict = client.put(
        f"/api/users/{user_id}",
        headers=csrf_headers(client),
        json={"email": "ana@example.com"},
    )
    assert conflict.status_code == 409

    deleted = client.delete(
        f"/api/users/{user_id}",
        headers=csrf_headers(client),
    )
    assert deleted.status_code == 204
    assert client.get(f"/api/users/{user_id}").status_code == 404


def test_state_changes_require_valid_csrf_token(client):
    assert register(client).status_code == 201
    assert login(client).status_code == 200

    response = client.post(
        "/api/users",
        json={"name": "Sin CSRF", "email": "no-csrf@example.com", "password": PASSWORD},
    )
    assert response.status_code == 403


def test_authentication_logs_structured_events_without_passwords(client, caplog):
    with caplog.at_level(logging.INFO):
        assert register(client).status_code == 201
        assert login(client, email="missing@example.com").status_code == 401
        assert login(client).status_code == 200

    events = [getattr(record, "event", None) for record in caplog.records]
    assert "user_registered" in events
    assert "user_login_failed" in events
    assert "user_login_succeeded" in events
    assert PASSWORD not in caplog.text
