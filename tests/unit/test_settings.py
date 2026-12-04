from __future__ import annotations

import pytest

from app.core.settings import SettingsError, load_settings


def test_defaults_are_safe() -> None:
    s = load_settings()
    assert s.live_orders_enabled is False
    assert s.trading_mode == "PAPER"
    assert s.app_host == "127.0.0.1"
    assert s.initial_capital_paise == 5_000_000


@pytest.mark.parametrize("value", ["true", "TRUE", "1", "yes", "on", "maybe"])
def test_live_orders_enabled_rejected(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("LIVE_ORDERS_ENABLED", value)
    with pytest.raises(SettingsError, match="LIVE_ORDERS_ENABLED"):
        load_settings()


@pytest.mark.parametrize("value", ["false", "FALSE", "0", "no", ""])
def test_live_orders_disabled_accepted(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("LIVE_ORDERS_ENABLED", value)
    assert load_settings().live_orders_enabled is False


def test_create_app_refuses_live_orders(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.main import create_app

    monkeypatch.setenv("LIVE_ORDERS_ENABLED", "true")
    with pytest.raises(SettingsError):
        create_app()


def test_non_local_bind_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_HOST", "0.0.0.0")  # noqa: S104 - proving it is refused
    with pytest.raises(SettingsError, match="not local"):
        load_settings()


def test_blank_optional_values(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAX_DATA_AGE_SECONDS", "")
    assert load_settings().max_data_age_seconds is None


def test_no_credential_fields() -> None:
    from app.core.settings import Settings

    bad = ("secret", "password", "pin", "token", "totp", "app_id", "api_key")
    for name in Settings.model_fields:
        assert not any(b in name for b in bad), name


def test_default_database_is_outside_repo(monkeypatch: pytest.MonkeyPatch) -> None:
    from pathlib import Path

    monkeypatch.delenv("DATABASE_URL", raising=False)
    url = load_settings().resolved_database_url
    repo = Path(__file__).resolve().parents[2]
    assert str(repo).replace("\\", "/") not in url
