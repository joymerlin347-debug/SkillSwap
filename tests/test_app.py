from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta

import pytest
from werkzeug.security import check_password_hash

from app import create_app


@pytest.fixture
def app(tmp_path):
    application = create_app({
        "TESTING": True,
        "SECRET_KEY": "test-secret-key",
        "DATABASE": str(tmp_path / "test-skillswap.sqlite3"),
    })
    yield application


@pytest.fixture
def client(app):
    return app.test_client()


def csrf_token(client, path="/"):
    response = client.get(path)
    assert response.status_code == 200
    match = re.search(rb'name="csrf_token" value="([^"]+)"', response.data)
    assert match, f"CSRF token was not rendered on {path}"
    return match.group(1).decode()


def register(client, name, email):
    token = csrf_token(client, "/register")
    response = client.post("/register", data={
        "csrf_token": token, "name": name, "email": email,
        "password": "valid-password-123", "bio": f"About {name}",
    }, follow_redirects=True)
    assert response.status_code == 200
    return response


def add_skill(client, name, mode):
    token = csrf_token(client, "/skills")
    response = client.post("/skills", data={
        "csrf_token": token, "name": name, "mode": mode, "category": "Test",
    }, follow_redirects=True)
    assert response.status_code == 200
    return response


def db_rows(app, query, parameters=()):
    with sqlite3.connect(app.config["DATABASE"]) as db:
        db.row_factory = sqlite3.Row
        return db.execute(query, parameters).fetchall()


def test_registration_password_hash_and_validation(app, client):
    response = register(client, "Avery Student", "AVERY@example.edu")
    assert b"Avery Student" in response.data
    user = db_rows(app, "SELECT * FROM users WHERE email = ?", ("avery@example.edu",))[0]
    assert user["password_hash"] != "valid-password-123"
    assert check_password_hash(user["password_hash"], "valid-password-123")

    # Registration redirects authenticated users; validate invalid and duplicate
    # submissions with a separate anonymous client to exercise the form handler.
    anonymous = app.test_client()
    bad = anonymous.post("/register", data={
        "csrf_token": csrf_token(anonymous, "/register"), "name": "Bad", "email": "not-an-email", "password": "short",
    })
    assert bad.status_code == 200
    assert b"valid email" in bad.data
    duplicate = anonymous.post("/register", data={
        "csrf_token": csrf_token(anonymous, "/register"), "name": "Avery Again", "email": "avery@EXAMPLE.edu",
        "password": "valid-password-123",
    })
    assert duplicate.status_code == 200
    assert len(db_rows(app, "SELECT id FROM users WHERE email = ?", ("avery@example.edu",))) == 1


def test_login_logout_and_protected_routes(client):
    register(client, "Login Student", "login@example.edu")
    # /logout only accepts POST, so fetch the token from a normal authenticated page.
    token = csrf_token(client, "/dashboard")
    client.post("/logout", data={"csrf_token": token}, follow_redirects=True)
    login_token = csrf_token(client, "/login")
    failed = client.post("/login", data={
        "csrf_token": login_token, "email": "login@example.edu", "password": "wrong-password",
    })
    # Jinja HTML-escapes apostrophes in the app's flash message.
    assert b"Email or password wasn&#39;t recognized." in failed.data
    login_token = csrf_token(client, "/login")
    success = client.post("/login", data={
        "csrf_token": login_token, "email": "LOGIN@example.edu", "password": "valid-password-123",
    }, follow_redirects=True)
    assert success.status_code == 200
    assert b"Login Student" in success.data


def test_csrf_required_for_post(client):
    response = client.post("/register", data={
        "name": "No Token", "email": "none@example.edu", "password": "valid-password-123",
    })
    assert response.status_code == 400


def test_skill_create_delete_and_duplicate_validation(app, client):
    register(client, "Skill Student", "skills@example.edu")
    add_skill(client, "Python", "teach")
    duplicate = client.post("/skills", data={
        "csrf_token": csrf_token(client, "/skills"), "name": "Python", "mode": "teach",
    })
    assert b"already on your list" in duplicate.data
    invalid = client.post("/skills", data={
        "csrf_token": csrf_token(client, "/skills"), "name": "", "mode": "other",
    })
    assert b"Add a skill name" in invalid.data
    skill_id = db_rows(app, "SELECT id FROM skills")[0]["id"]
    deleted = client.post(f"/skills/{skill_id}/delete", data={"csrf_token": csrf_token(client, "/skills")})
    assert deleted.status_code == 302
    assert db_rows(app, "SELECT id FROM skills") == []


def test_reciprocal_matches_and_dashboard_total(client):
    register(client, "Match Owner", "owner@example.edu")
    add_skill(client, "Python", "teach")
    add_skill(client, "Design", "learn")
    for number in range(4):
        peer = client.application.test_client()
        register(peer, f"Peer {number}", f"peer{number}@example.edu")
        add_skill(peer, "python", "learn")
    nonmatch = client.application.test_client()
    register(nonmatch, "Non Match", "nonmatch@example.edu")
    # Photography does not reciprocate with either of the owner's skills.
    add_skill(nonmatch, "Photography", "teach")

    dashboard = client.get("/dashboard")
    assert dashboard.status_code == 200
    assert b'<span class="stat-value">4</span><span class="stat-label">Skill matches to explore</span>' in dashboard.data
    assert dashboard.data.count(b"Could swap skills") == 3
    matches = client.get("/matches")
    assert matches.status_code == 200
    assert matches.data.count(b"GOOD MATCH") == 4


def test_connection_requests_are_unique_in_both_directions(app, client):
    register(client, "First Student", "first@example.edu")
    first_id = db_rows(app, "SELECT id FROM users WHERE email='first@example.edu'")[0]["id"]
    second = client.application.test_client()
    register(second, "Second Student", "second@example.edu")
    second_id = db_rows(app, "SELECT id FROM users WHERE email='second@example.edu'")[0]["id"]

    client.post(f"/connections/request/{second_id}", data={"csrf_token": csrf_token(client, "/explore")})
    second.post(f"/connections/request/{first_id}", data={"csrf_token": csrf_token(second, "/explore")})
    rows = db_rows(app, "SELECT id FROM connections")
    assert len(rows) == 1

    # The database trigger also prevents bypassing the application route.
    with sqlite3.connect(app.config["DATABASE"]) as db:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO connections (requester_id, recipient_id) VALUES (?, ?)", (second_id, first_id))

    connection_id = db_rows(app, "SELECT id FROM connections")[0]["id"]
    accepted = second.post(
        f"/connections/{connection_id}/accept",
        data={"csrf_token": csrf_token(second, "/connections")}, follow_redirects=True,
    )
    assert b"Connection accepted" in accepted.data
    assert db_rows(app, "SELECT status FROM connections")[0]["status"] == "accepted"
    assert b"First Student" in client.get("/connections").data


def test_explore_search_and_user_cannot_connect_to_self(client):
    register(client, "Explorer", "explorer@example.edu")
    add_skill(client, "Photography", "teach")
    other = client.application.test_client()
    register(other, "Taylor Photo", "taylor@example.edu")
    add_skill(other, "Photography", "learn")
    found = client.get("/explore?q=Photography")
    assert b"Taylor Photo" in found.data
    assert b"Photography" in found.data
    user_id = client.application.test_client().get("/dashboard")
    token = csrf_token(client, "/connections")
    own_id = db_rows(client.application, "SELECT id FROM users WHERE email='explorer@example.edu'")[0]["id"]
    response = client.post(f"/connections/request/{own_id}", data={"csrf_token": token})
    assert response.status_code == 400
    assert user_id.status_code == 302


def test_learning_session_schedule_complete_and_invalid_time(app, client):
    register(client, "Host Student", "host@example.edu")
    host_id = db_rows(app, "SELECT id FROM users WHERE email='host@example.edu'")[0]["id"]
    guest = client.application.test_client()
    register(guest, "Guest Student", "guest@example.edu")
    guest_id = db_rows(app, "SELECT id FROM users WHERE email='guest@example.edu'")[0]["id"]
    client.post(f"/connections/request/{guest_id}", data={"csrf_token": csrf_token(client, "/explore")})
    connection_id = db_rows(app, "SELECT id FROM connections")[0]["id"]
    guest.post(f"/connections/{connection_id}/accept", data={"csrf_token": csrf_token(guest, "/connections")})

    invalid = client.post("/sessions", data={
        "csrf_token": csrf_token(client, "/sessions"), "partner_id": guest_id,
        "title": "Invalid time", "starts_at": "not-a-date",
    }, follow_redirects=True)
    assert b"pick a future date and time" in invalid.data
    future = (datetime.now() + timedelta(days=2)).replace(second=0, microsecond=0).strftime("%Y-%m-%dT%H:%M")
    scheduled = client.post("/sessions", data={
        "csrf_token": csrf_token(client, "/sessions"), "partner_id": guest_id,
        "title": "Python study", "starts_at": future,
    }, follow_redirects=True)
    assert b"Learning session scheduled" in scheduled.data
    record = db_rows(app, "SELECT * FROM learning_sessions")[0]
    assert record["host_id"] == host_id and record["guest_id"] == guest_id
    completed = client.post(
        f"/sessions/{record['id']}/complete",
        data={"csrf_token": csrf_token(client, "/sessions")}, follow_redirects=True,
    )
    assert b"completed" in completed.data
    assert db_rows(app, "SELECT status FROM learning_sessions")[0]["status"] == "completed"


def test_routes_render_and_static_assets_are_connected(client):
    landing = client.get("/")
    assert landing.status_code == 200
    assert b"static/css/style.css" in landing.data
    assert b"static/js/main.js" in landing.data
    register(client, "Route Student", "routes@example.edu")
    for path in ("/dashboard", "/skills", "/matches", "/explore", "/connections", "/sessions"):
        assert client.get(path).status_code == 200, path
    assert client.get("/does-not-exist").status_code == 404
