"""Composition root: settings validation, local guard, health route, static UI."""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import sessionmaker
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__
from app.api.v1 import data, health
from app.core.calendar import TradingCalendar
from app.core.security import LocalGuardMiddleware, error_response, new_launch_token
from app.core.settings import Settings, load_settings
from app.persistence.db import make_engine, restrict_permissions
from app.persistence.migrate import upgrade_to_head
from app.services.datasets import ImportRejected

STATIC_DIR = Path(__file__).parent / "static"
TOKEN_PLACEHOLDER = "__SPRINGPAD_LAUNCH_TOKEN__"  # noqa: S105 - template marker, not a secret
log = logging.getLogger("springpad")


def create_app(
    settings: Settings | None = None,
    *,
    clock: Callable[[], int] | None = None,
    calendar: TradingCalendar | None = None,
) -> FastAPI:
    """Build the app. Raises ``SettingsError`` on unsafe settings (e.g. live orders enabled)."""
    cfg = settings or load_settings()
    token = new_launch_token()
    engine = make_engine(cfg.resolved_database_url)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        upgrade_to_head(cfg.resolved_database_url)
        restrict_permissions(cfg.resolved_database_url)
        yield
        engine.dispose()

    app = FastAPI(
        title="SpringPad Algo Trader",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
    )
    app.state.settings = cfg
    app.state.engine = engine
    app.state.launch_token = token
    app.state.session_factory = session_factory
    app.state.clock = clock or (lambda: int(time.time()))
    app.state.calendar = calendar or TradingCalendar.from_directory()

    app.add_middleware(
        LocalGuardMiddleware,
        allowed_hosts=cfg.allowed_hosts,
        allowed_origins=cfg.allowed_origins,
        token=token,
    )
    _install_error_handlers(app)
    app.include_router(health.router, prefix="/api/v1")
    app.include_router(data.router, prefix="/api/v1")

    @app.get("/", include_in_schema=False)
    def index() -> HTMLResponse:
        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        return HTMLResponse(html.replace(TOKEN_PLACEHOLDER, token))

    if (STATIC_DIR / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")
    return app


def _cid(request: Request) -> str:
    return str(getattr(request.state, "correlation_id", "unknown"))


def _install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> Response:
        return error_response(
            exc.status_code, f"http_{exc.status_code}", str(exc.detail), _cid(request)
        )

    @app.exception_handler(ImportRejected)
    async def _rejected(request: Request, exc: ImportRejected) -> Response:
        return error_response(exc.status, exc.code, exc.message, _cid(request), exc.details)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> Response:
        details = [
            {"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()
        ]
        return error_response(422, "validation_error", "Invalid request", _cid(request), details)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error", extra={"correlation_id": _cid(request)})
        return error_response(500, "internal_error", "Internal error", _cid(request))
