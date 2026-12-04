"""Startup-validated settings (plan Appendix B, section 9).

No credential fields exist here by design (D13). ``LIVE_ORDERS_ENABLED=true`` is rejected.
"""

from __future__ import annotations

from datetime import time
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from platformdirs import user_data_dir
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost"})


class SettingsError(RuntimeError):
    """Raised when startup settings are unsafe or invalid."""


def default_data_dir() -> Path:
    """Per-user app-data directory (never inside the repo, plan 5.4)."""
    return Path(user_data_dir("SpringPad", appauthor=False, roaming=True))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", case_sensitive=False
    )

    app_env: Literal["development", "production", "test"] = "development"
    app_host: str = "127.0.0.1"
    app_port: int = Field(default=8000, ge=1, le=65535)
    app_timezone: str = "Asia/Kolkata"
    database_url: str | None = None
    trading_mode: Literal["PAPER"] = "PAPER"
    live_orders_enabled: bool = False
    allow_non_local_bind: bool = False
    initial_capital_paise: int = Field(default=5_000_000, gt=0)
    risk_per_trade: float = Field(default=0.005, gt=0, le=1)
    daily_loss_limit: float = Field(default=0.015, gt=0, le=1)
    max_open_positions: int = Field(default=3, ge=1)
    max_position_allocation: float = Field(default=0.33, gt=0, le=1)
    last_entry_time_mis: time = time(14, 45)
    leverage: float = Field(default=1.0, ge=1.0)
    allow_short: bool = False
    square_off_time: time = time(15, 15)
    default_stop_pct: float = Field(default=0.015, gt=0, lt=1)
    default_target_r: float = Field(default=2.0, gt=0)
    cost_profile: str = "fyers_standard"
    slippage_bps: float = Field(default=5, ge=0)
    min_trades_for_metrics: int = Field(default=30, ge=1)
    oos_split: float = Field(default=0.30, gt=0, lt=1)
    fyers_redirect_uri: str = "http://127.0.0.1:8000/api/v1/auth/fyers/callback"
    fyers_plan: Literal["STANDARD", "PRIME"] = "STANDARD"
    max_data_age_seconds: int | None = Field(default=None, ge=1)
    live_5m_watchlist_cap: int = Field(default=10, ge=1)

    @field_validator("database_url", "max_data_age_seconds", mode="before")
    @classmethod
    def _blank_is_none(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("live_orders_enabled", mode="before")
    @classmethod
    def _reject_live_orders(cls, value: Any) -> Any:
        # Fail closed: anything that is not an explicit false is an error.
        if isinstance(value, str):
            value = value.strip().lower()
        if value in (False, 0, "false", "0", "no", "off", "", None):
            return False
        raise ValueError(
            "LIVE_ORDERS_ENABLED must be false: live order placement does not exist in this app"
        )

    @model_validator(mode="after")
    def _check_bind(self) -> Settings:
        if self.app_host not in LOCAL_HOSTS and not self.allow_non_local_bind:
            raise ValueError(
                f"APP_HOST={self.app_host!r} is not local; the app binds 127.0.0.1 only "
                "(ALLOW_NON_LOCAL_BIND=true is unsupported)"
            )
        return self

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(default_data_dir() / 'springpad.sqlite3').as_posix()}"

    @property
    def allowed_hosts(self) -> frozenset[str]:
        return frozenset(f"{h}:{self.app_port}" for h in LOCAL_HOSTS)

    @property
    def allowed_origins(self) -> frozenset[str]:
        return frozenset(f"http://{h}" for h in self.allowed_hosts)


@lru_cache
def get_settings() -> Settings:
    return load_settings()


def load_settings() -> Settings:
    """Build settings, converting validation errors into one clear startup error."""
    try:
        return Settings()
    except ValueError as exc:  # pydantic.ValidationError subclasses ValueError
        raise SettingsError(f"Invalid startup settings: {exc}") from exc
