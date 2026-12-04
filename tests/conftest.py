from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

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
