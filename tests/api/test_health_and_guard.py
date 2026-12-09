from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import ORIGIN

TOKEN_HEADER = "X-Springpad-Token"


def test_health_reports_disabled_order_routing(client: TestClient) -> None:
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    body = r.json()
    assert body["live_orders_enabled"] is False
    assert body["features"]["order_routing"] == "DISABLED"
    assert body["features"]["trading_mode"] == "PAPER"
    assert body["database"]["status"] == "ok"
    assert r.headers["x-correlation-id"]


def test_foreign_host_rejected_with_421(client: TestClient) -> None:
    r = client.get("/api/v1/health", headers={"Host": "evil.example:8000"})
    assert r.status_code == 421
    assert r.json()["code"] == "misdirected_host"


def test_localhost_host_allowed(client: TestClient) -> None:
    assert client.get("/api/v1/health", headers={"Host": "localhost:8000"}).status_code == 200


def test_wrong_port_host_rejected(client: TestClient) -> None:
    assert client.get("/api/v1/health", headers={"Host": "127.0.0.1:9999"}).status_code == 421


def test_post_without_origin_or_token_rejected(client: TestClient) -> None:
    r = client.post("/api/v1/health")
    assert r.status_code == 403


def test_post_with_forged_origin_rejected(client: TestClient) -> None:
    token = client.app.state.launch_token  # type: ignore[attr-defined]
    r = client.post(
        "/api/v1/health", headers={"Origin": "http://evil.example", TOKEN_HEADER: token}
    )
    assert r.status_code == 403
    assert r.json()["code"] == "origin_not_allowed"


def test_post_with_bad_token_rejected(client: TestClient) -> None:
    r = client.post("/api/v1/health", headers={"Origin": ORIGIN, TOKEN_HEADER: "nope"})
    assert r.status_code == 403
    assert r.json()["code"] == "invalid_token"


def test_valid_origin_and_token_pass_guard(client: TestClient) -> None:
    token = client.app.state.launch_token  # type: ignore[attr-defined]
    r = client.post("/api/v1/health", headers={"Origin": ORIGIN, TOKEN_HEADER: token})
    # Guard passed; the route itself only supports GET, so 405 (structured), not 403.
    assert r.status_code == 405
    assert r.json()["code"] == "http_405"


def test_no_cors_headers(client: TestClient) -> None:
    r = client.get("/api/v1/health", headers={"Origin": ORIGIN})
    assert "access-control-allow-origin" not in r.headers


def test_index_serves_ui_with_injected_token(client: TestClient) -> None:
    r = client.get("/")
    assert r.status_code == 200
    token = client.app.state.launch_token  # type: ignore[attr-defined]
    assert token in r.text
    assert "__SPRINGPAD_LAUNCH_TOKEN__" not in r.text
    assert '<div id="root">' in r.text
    assert "/assets/" in r.text  # built UI bundle is referenced


def test_not_found_is_structured(client: TestClient) -> None:
    r = client.get("/api/v1/nope")
    assert r.status_code == 404
    assert set(r.json()) >= {"code", "message", "correlation_id"}


def test_no_secret_or_stack_in_errors(client: TestClient) -> None:
    text = client.get("/api/v1/nope").text + client.get("/api/v1/health").text
    assert "Traceback" not in text
    assert "sqlite" not in text.lower()


def test_database_has_wal_and_foreign_keys(client: TestClient) -> None:
    from sqlalchemy import text

    engine = client.app.state.engine  # type: ignore[attr-defined]
    with engine.connect() as conn:
        assert conn.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert conn.execute(text("PRAGMA busy_timeout")).scalar() == 5000


def test_built_bundle_is_served(client: TestClient) -> None:
    import re

    html = client.get("/").text
    script = re.search(r'src="(/assets/[^"]+\.js)"', html)
    assert script, "index.html must reference the built JS bundle"
    r = client.get(script.group(1))
    assert r.status_code == 200
    assert "javascript" in r.headers["content-type"]
