"""Safety tests: live order placement must not exist anywhere."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
ORDER_PATH = re.compile(r"order|place|modify|cancel|basket|execute", re.IGNORECASE)
ORDER_CODE = re.compile(
    r"place_order|modify_order|cancel_order|place_basket|exit_positions|"
    r"convert_position|fyers_apiv3\.fyersModel\.|\.place_|\.modify_|\.cancel_",
    re.IGNORECASE,
)


def test_route_table_has_no_order_endpoints(client: TestClient) -> None:
    paths = [r.path for r in client.app.routes if isinstance(r, APIRoute)]  # type: ignore[attr-defined]
    assert paths, "expected routes"
    offenders = [p for p in paths if ORDER_PATH.search(p)]
    assert offenders == []


def test_openapi_has_no_order_endpoints(client: TestClient) -> None:
    paths = list(client.app.openapi()["paths"])  # type: ignore[attr-defined]
    assert [p for p in paths if ORDER_PATH.search(p)] == []


def test_no_order_functions_in_source() -> None:
    hits: list[str] = []
    for path in (REPO / "app").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        for line_no, line in enumerate(text.splitlines(), 1):
            if ORDER_CODE.search(line):
                hits.append(f"{path.relative_to(REPO)}:{line_no}: {line.strip()}")
    assert hits == []


def test_static_ui_has_no_order_controls() -> None:
    html = (REPO / "app" / "static" / "index.html").read_text(encoding="utf-8").lower()
    assert "place order" not in html
    assert "<form" not in html


FORBIDDEN_UI = re.compile(
    r"place order|buy now|sell now|order entry|submit order|modify order|cancel order|execute trade",
    re.IGNORECASE,
)


def test_built_ui_bundle_has_no_order_controls() -> None:
    assets = REPO / "app" / "static" / "assets"
    bundles = list(assets.glob("*.js")) if assets.is_dir() else []
    assert bundles, "built UI assets are committed under app/static/assets (run build-ui)"
    for bundle in bundles:
        assert FORBIDDEN_UI.search(bundle.read_text(encoding="utf-8")) is None, bundle.name
