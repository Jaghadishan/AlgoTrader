from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlalchemy import text

router = APIRouter()


class ComponentStatus(BaseModel):
    status: Literal["ok", "error", "not_configured"]
    detail: str | None = None


class FeatureFlags(BaseModel):
    live_orders_enabled: Literal[False] = False
    order_routing: Literal["DISABLED"] = "DISABLED"
    trading_mode: Literal["PAPER"] = "PAPER"


class HealthResponse(BaseModel):
    app: ComponentStatus
    database: ComponentStatus
    scheduler: ComponentStatus
    data_provider: ComponentStatus
    features: FeatureFlags
    live_orders_enabled: Literal[False] = False
    version: str


@router.get("/health", response_model=HealthResponse)
def health(request: Request) -> HealthResponse:
    engine = request.app.state.engine
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        database = ComponentStatus(status="ok")
    except Exception:
        # Never expose driver messages or paths through the API (plan section 9).
        database = ComponentStatus(status="error", detail="database unavailable")
    return HealthResponse(
        app=ComponentStatus(status="ok"),
        database=database,
        scheduler=ComponentStatus(status="not_configured", detail="arrives in a later phase"),
        data_provider=ComponentStatus(status="not_configured", detail="arrives in Phase 1B"),
        features=FeatureFlags(),
        version=request.app.version,
    )
