"""Signing in, and that nothing but signing in and the health check works without it."""

from __future__ import annotations

import pytest

from statesync import auth, settings
from statesync.main import app


@pytest.fixture
async def stranger(api):
    api.cookies.clear()
    return api


async def test_the_right_password_gives_a_cookie_that_scripts_and_other_sites_cannot_use(stranger):
    reply = await stranger.post("/session", json={"password": "open sesame"})
    assert reply.status_code == 204
    cookie = reply.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert (await stranger.get("/workspaces")).status_code == 200
    await stranger.delete("/session")
    assert (await stranger.get("/workspaces")).status_code == 401


async def test_a_wrong_password_is_refused_and_guessing_is_slowed_down(stranger):
    for _ in range(auth.SIGN_INS_PER_MINUTE):
        assert (await stranger.post("/session", json={"password": "guess"})).status_code == 401
    blocked = await stranger.post("/session", json={"password": "open sesame"})
    assert blocked.status_code == 429 and int(blocked.headers["retry-after"]) > 0


async def test_every_other_route_needs_a_signed_in_person(stranger):
    checked = 0
    for path, methods in app.openapi()["paths"].items():
        for method in methods:
            if path in ("/api/session", "/api/health"):
                continue
            url = path.removeprefix("/api").replace("{turn_index}", "1").replace("{", "").replace("}", "")
            assert (await stranger.request(method.upper(), url, json={})).status_code == 401, (method, path)
            checked += 1
    assert checked > 20


async def test_a_cookie_without_the_header_is_not_enough(api):
    """Another site can make a browser send a form, but not this header."""
    api.headers.pop("X-StateSync")
    assert (await api.get("/workspaces")).status_code == 403
    assert (await api.post("/session", json={"password": "open sesame"})).status_code == 403


async def test_a_cookie_cannot_be_made_up_extended_or_outlive_the_password(database, monkeypatch):
    session = auth.new_session()
    expires, signature = session.split(".")
    assert auth.is_valid(session)
    assert not auth.is_valid("") and not auth.is_valid("x.y") and not auth.is_valid(f"{int(expires) + 1}.{signature}")
    monkeypatch.setattr(auth.time, "time", lambda: int(expires) + 1)
    assert not auth.is_valid(session)
    monkeypatch.undo()


async def test_a_new_password_signs_everyone_out(api, monkeypatch):
    monkeypatch.setattr(settings, "APP_PASSWORD", "changed")
    assert (await api.get("/workspaces")).status_code == 401
