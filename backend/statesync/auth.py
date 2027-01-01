"""
Signing in: one password for the company (APP_PASSWORD). Everyone who signs in sees the same workspaces and
conversations.

A correct password is exchanged for a cookie holding an expiry time and a signature over it. Page scripts
cannot read the cookie (HttpOnly), other sites cannot send it (SameSite=Strict), and a request must also carry
the X-StateSync header, which another site cannot add without the browser asking this server first. The
signature depends on the password, so changing the password signs everyone out.
"""

from __future__ import annotations

import hashlib
import hmac
import time
from collections import defaultdict, deque

from fastapi import Request, Response

from statesync import settings
from statesync.problem import Problem

COOKIE = "statesync_session"
HEADER = "X-StateSync"
SESSION_S = 7 * 24 * 3600
SIGN_INS_PER_MINUTE = 10      # per address: enough for a typo, too few to guess a password
QUESTIONS_PER_MINUTE = 30     # for everyone together: each question spends model credit


class RateLimit:
    """At most `per_minute` events per key in any 60 seconds."""

    def __init__(self, per_minute: int) -> None:
        self.per_minute = per_minute
        self._events: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> None:
        now, events = time.monotonic(), self._events[key]
        while events and now - events[0] >= 60:
            events.popleft()
        if len(events) >= self.per_minute:
            raise TooMany(int(60 - (now - events[0])) + 1)
        events.append(now)


class TooMany(Problem):
    def __init__(self, retry_after_s: int) -> None:
        super().__init__(429, "Too many requests. Try again shortly.")
        self.retry_after_s = retry_after_s


sign_ins = RateLimit(SIGN_INS_PER_MINUTE)
questions = RateLimit(QUESTIONS_PER_MINUTE)


def _signature(expires: str) -> str:
    key = settings.secret_key() + settings.APP_PASSWORD.encode()
    return hmac.new(key, f"session:{expires}".encode(), hashlib.sha256).hexdigest()


def new_session() -> str:
    expires = str(int(time.time()) + SESSION_S)
    return f"{expires}.{_signature(expires)}"


def is_valid(session: str) -> bool:
    expires, _, signature = session.partition(".")
    return hmac.compare_digest(signature.encode(), _signature(expires).encode()) and int(expires) > time.time()


def require_header(request: Request) -> None:
    if request.headers.get(HEADER) != "1":
        raise Problem(403, f"The {HEADER} header is required.")


def sign_in(request: Request, response: Response, password: str) -> None:
    require_header(request)
    sign_ins.check(request.client.host if request.client else "unknown")
    if not hmac.compare_digest(password.encode(), settings.APP_PASSWORD.encode()):
        raise Problem(401, "That password is not right.")
    response.set_cookie(COOKIE, new_session(), max_age=SESSION_S, httponly=True, samesite="strict",
                        secure=request.headers.get("x-forwarded-proto", request.url.scheme) == "https")


async def require_sign_in(request: Request) -> None:
    """FastAPI dependency on every route except signing in and the health check."""
    if not is_valid(request.cookies.get(COOKIE, "")):
        raise Problem(401, "Please sign in.")
    require_header(request)


async def spend_question() -> None:
    """FastAPI dependency on the routes that call a model."""
    questions.check("everyone")
