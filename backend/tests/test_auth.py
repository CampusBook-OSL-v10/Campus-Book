"""OWNER: Anas Rehman (F2024266098) - Sprint 2."""
import jwt

from app.security import make_token


def test_register_login_me(client):
    r = client.post("/auth/register", json={"name": "Ali", "email": "Ali@Test.local", "password": "password123"})
    assert r.status_code == 201 and r.json()["role"] == "student" and "password" not in r.text
    r = client.post("/auth/login", json={"email": "ali@test.local", "password": "password123"})
    assert r.status_code == 200 and r.json()["token_type"] == "bearer"
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"})
    assert me.status_code == 200 and me.json()["email"] == "ali@test.local"


def test_duplicate_email_rejected(client):
    body = {"name": "Ali", "email": "ali@test.local", "password": "password123"}
    assert client.post("/auth/register", json=body).status_code == 201
    assert client.post("/auth/register", json=body).status_code == 409


def test_cannot_register_as_admin(client):
    r = client.post("/auth/register", json={"name": "Eve", "email": "eve@test.local", "password": "password123", "role": "admin"})
    assert r.status_code == 422


def test_short_password_rejected(client):
    r = client.post("/auth/register", json={"name": "Eve", "email": "eve@test.local", "password": "short"})
    assert r.status_code == 422


def test_wrong_password_and_unknown_user_look_the_same(client, make_user):
    make_user("ali")
    a = client.post("/auth/login", json={"email": "ali@test.local", "password": "nope-nope-1"})
    b = client.post("/auth/login", json={"email": "ghost@test.local", "password": "nope-nope-1"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_protected_routes_need_a_valid_token(client, settings):
    assert client.get("/resources").status_code == 401
    assert client.get("/resources", headers={"Authorization": "Bearer garbage"}).status_code == 401
    forged = make_token(1, "admin", "some-other-secret", 5)
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401
    expired = make_token(1, "admin", settings.jwt_secret, -1)
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401


def test_token_with_unknown_algorithm_is_refused(client, settings):
    none_token = jwt.encode({"sub": "1", "exp": 9999999999}, key="", algorithm="none")
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {none_token}"}).status_code == 401
