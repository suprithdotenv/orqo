from conftest import PW, login
from app.models import User


def test_login_and_me(client, world):
    h = login(client, "admin@t.edu")
    assert client.get("/api/auth/me", headers=h).json()["role"] == "admin"


def test_bad_password_generic_error(client, world):
    r = client.post("/api/auth/login", json={"email": "admin@t.edu", "password": "nope"})
    r2 = client.post("/api/auth/login", json={"email": "ghost@t.edu", "password": "nope"})
    assert r.status_code == r2.status_code == 401 and r.json() == r2.json()


def test_lockout_after_repeated_failures(client, world):
    for _ in range(8):
        client.post("/api/auth/login", json={"email": "fac@t.edu", "password": "bad"})
    r = client.post("/api/auth/login", json={"email": "fac@t.edu", "password": PW})
    assert r.status_code == 423


def test_refresh_rotation_and_logout_revokes(client, world):
    r = client.post("/api/auth/login", json={"email": "fac@t.edu", "password": PW}).json()
    h = {"Authorization": f"Bearer {r['access_token']}"}
    new = client.post("/api/auth/refresh", json={"refresh_token": r["refresh_token"]})
    assert new.status_code == 200
    assert client.post("/api/auth/refresh", json={"refresh_token": r["refresh_token"]}).status_code == 401  # reuse
    assert client.get("/api/auth/me", headers=h).status_code == 401  # old session revoked by rotation
    h2 = {"Authorization": f"Bearer {new.json()['access_token']}"}
    assert client.get("/api/auth/me", headers=h2).status_code == 200
    assert client.post("/api/auth/logout", headers=h2).status_code == 204
    assert client.get("/api/auth/me", headers=h2).status_code == 401


def test_roles_enforced_server_side(client, world):
    assert client.post("/api/admin/departments", json={"code": "X", "name": "X"}, headers=world.fac_h).status_code == 403
    assert client.post("/api/admin/departments", json={"code": "X", "name": "X"}).status_code == 401
    (u, _), = world.make_students(1)
    sh = world.student_h(u.email)
    assert client.get("/api/admin/audit-logs", headers=sh).status_code == 403
    assert client.get("/api/questions", headers=sh).status_code == 403


def test_disabled_user_cannot_use_existing_token(client, world, db):
    h = login(client, "fac@t.edu")
    u = db.query(User).filter(User.email == "fac@t.edu").one()
    u.is_active = False
    db.commit()
    assert client.get("/api/auth/me", headers=h).status_code == 401


def test_change_password_revokes_sessions(client, world):
    h = login(client, "fac@t.edu")
    r = client.post("/api/auth/change-password", headers=h,
                    json={"current_password": PW, "new_password": "AnotherLongPass1!"})
    assert r.status_code == 204
    assert client.get("/api/auth/me", headers=h).status_code == 401
    login(client, "fac@t.edu", "AnotherLongPass1!")


def test_password_reset_flow(client, world, db, caplog):
    import logging
    with caplog.at_level(logging.WARNING, logger="orqo.mail"):
        assert client.post("/api/auth/forgot-password", json={"email": "fac@t.edu"}).status_code == 202
        assert client.post("/api/auth/forgot-password", json={"email": "nobody@t.edu"}).status_code == 202
    tok = [r.getMessage() for r in caplog.records if "Reset token" in r.getMessage()][0].split("Reset token (valid 1h): ")[1]
    assert client.post("/api/auth/reset-password", json={"token": tok, "new_password": "BrandNewPass123"}).status_code == 204
    assert client.post("/api/auth/reset-password", json={"token": tok, "new_password": "BrandNewPass124"}).status_code == 400
    login(client, "fac@t.edu", "BrandNewPass123")
