"""Local-surface defences (plan section 9): Host allow-list, Origin + per-launch token, errors."""

from __future__ import annotations

import hmac
import secrets
import uuid
from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.types import ASGIApp

TOKEN_HEADER = "x-springpad-token"  # noqa: S105 - header name, not a secret
CORRELATION_HEADER = "x-correlation-id"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

Next = Callable[[Request], Awaitable[Response]]


def new_launch_token() -> str:
    return secrets.token_urlsafe(32)


def error_response(
    status: int,
    code: str,
    message: str,
    correlation_id: str,
    details: object | None = None,
) -> JSONResponse:
    body: dict[str, object] = {"code": code, "message": message, "correlation_id": correlation_id}
    if details is not None:
        body["details"] = details
    return JSONResponse(body, status_code=status, headers={CORRELATION_HEADER: correlation_id})


class LocalGuardMiddleware(BaseHTTPMiddleware):
    """Reject foreign Host headers (421) and forged state-changing requests (403)."""

    def __init__(
        self,
        app: ASGIApp,
        allowed_hosts: frozenset[str],
        allowed_origins: frozenset[str],
        token: str,
    ) -> None:
        super().__init__(app)
        self._hosts = allowed_hosts
        self._origins = allowed_origins
        self._token = token

    async def dispatch(self, request: Request, call_next: Next) -> Response:
        cid = request.headers.get(CORRELATION_HEADER) or uuid.uuid4().hex
        request.state.correlation_id = cid
        host = request.headers.get("host", "").lower()
        if host not in self._hosts:
            return error_response(421, "misdirected_host", "Host not allowed", cid)
        if request.method not in SAFE_METHODS:
            origin = request.headers.get("origin", "")
            if origin not in self._origins:
                return error_response(403, "origin_not_allowed", "Origin not allowed", cid)
            supplied = request.headers.get(TOKEN_HEADER, "")
            if not hmac.compare_digest(supplied.encode(), self._token.encode()):
                return error_response(403, "invalid_token", "Missing or invalid launch token", cid)
        response = await call_next(request)
        response.headers[CORRELATION_HEADER] = cid
        return response
