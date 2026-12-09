from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.settings import Settings
from app.main import create_app

HOST = "127.0.0.1:8000"
ORIGIN = f"http://{HOST}"


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Hermetic settings: no ambient env vars, never read a developer .env file."""
    import os

    for key in list(os.environ):
        if key.upper() in {f.upper() for f in Settings.model_fields} | {"ALLOW_NON_LOCAL_BIND"}:
            monkeypatch.delenv(key, raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'test.sqlite3').as_posix()}")


@pytest.fixture
def client() -> Iterator[TestClient]:
    app = create_app()
    with TestClient(app, base_url=ORIGIN) as c:
        yield c


SAMPLE_CSV = Path(__file__).resolve().parents[1] / "sample_data" / "SYNTHETIC_DEMO_5m.csv"
# After the last bar of the sample (2026-01-20) so every bar is complete.
CLOCK_AFTER_SAMPLE = 1_769_000_000


def guard_headers(client: TestClient) -> dict[str, str]:
    return {"Origin": ORIGIN, "X-Springpad-Token": client.app.state.launch_token}  # type: ignore[attr-defined]


@pytest.fixture
def make_client() -> Iterator[Callable[..., TestClient]]:
    """Factory so a test can create an app on the same DB again (restart) or fix the clock."""
    opened: list[TestClient] = []

    def factory(clock: Callable[[], int] | None = None) -> TestClient:
        app = create_app(clock=clock or (lambda: CLOCK_AFTER_SAMPLE))
        tc = TestClient(app, base_url=ORIGIN)
        tc.__enter__()
        opened.append(tc)
        return tc

    yield factory
    for tc in opened:
        tc.__exit__(None, None, None)


def import_sample(
    client: TestClient,
    *,
    symbol: str = "SYNTH",
    timeframe: str = "5m",
    adjustment_status: str = "unknown",
    content: bytes | None = None,
    filename: str = "SYNTHETIC_DEMO_5m.csv",
) -> Any:
    data = content if content is not None else SAMPLE_CSV.read_bytes()
    return client.post(
        "/api/v1/datasets/import-csv",
        headers=guard_headers(client),
        files={"file": (filename, data, "text/csv")},
        data={"symbol": symbol, "timeframe": timeframe, "adjustment_status": adjustment_status},
    )
