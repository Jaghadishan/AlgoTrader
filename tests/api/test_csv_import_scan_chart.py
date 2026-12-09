from __future__ import annotations

from collections.abc import Callable

from fastapi.testclient import TestClient
from sqlalchemy import text

from tests.conftest import SAMPLE_CSV, guard_headers, import_sample

V1 = "/api/v1"


def scan(client: TestClient, **extra: object) -> dict:  # type: ignore[type-arg]
    body = {"strategy_id": "ema_crossover", "symbol": "SYNTH", "timeframe": "5m", **extra}
    r = client.post(f"{V1}/scans", headers=guard_headers(client), json=body)
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


def test_import_returns_metadata_and_warns_on_unknown_adjustment(client: TestClient) -> None:
    r = import_sample(client)
    assert r.status_code == 201, r.text
    body = r.json()
    ds = body["dataset"]
    assert ds["rows_total"] == 900 and ds["rows_accepted"] == 900 and ds["rows_quarantined"] == 0
    assert ds["symbol"] == "SYNTH" and ds["timeframe"] == "5m"
    assert ds["data_source_label"] == "UPLOADED" and ds["adjustment_status"] == "unknown"
    assert len(ds["sha256"]) == 64 and ds["missing_bars"] == 0
    assert any("unknown" in w for w in body["warnings"])
    assert any("holiday list is unverified" in w for w in body["warnings"])


def test_import_requires_guard_headers(client: TestClient) -> None:
    r = client.post(
        f"{V1}/datasets/import-csv",
        files={"file": ("a.csv", b"x", "text/csv")},
        data={"symbol": "A", "timeframe": "5m", "adjustment_status": "unknown"},
    )
    assert r.status_code == 403


def test_same_file_twice_is_rejected_with_409(client: TestClient) -> None:
    assert import_sample(client).status_code == 201
    r = import_sample(client)
    assert r.status_code == 409 and r.json()["code"] == "dataset_already_imported"


def test_invalid_files_give_structured_specific_errors(client: TestClient) -> None:
    def err(**kw: object) -> tuple[int, dict]:  # type: ignore[type-arg]
        r = import_sample(client, **kw)  # type: ignore[arg-type]
        return r.status_code, r.json()

    status, body = err(content=b"timestamp,open,high,low,close\n1,2,3,4,5\n")
    assert (status, body["code"]) == (422, "missing_columns")
    assert body["details"]["required"][0] == "timestamp" and "volume" in body["message"]
    assert err(content=b"")[1]["code"] == "empty_file"
    assert err(filename="data.txt")[1]["code"] == "not_csv"
    assert err(symbol="bad symbol!")[1]["code"] == "invalid_symbol"
    assert err(timeframe="3m")[1]["code"] == "invalid_timeframe"
    assert err(adjustment_status="maybe")[1]["code"] == "invalid_adjustment_status"
    all_bad = (
        b"timestamp,open,high,low,close,volume\nnope,1,2,3,4,5\n2026-01-05 09:15:00,5,4,6,5,1\n"
    )
    status, body = err(content=all_bad)
    assert (status, body["code"]) == (422, "no_valid_rows")
    assert {r["reason"] for r in body["details"]["rejected"]} == {
        "unparsable_timestamp",
        "high_below_low",
    }
    for payload in (body,):
        assert set(payload) >= {"code", "message", "correlation_id"}


def test_partial_file_quarantines_bad_rows_with_downloadable_report(client: TestClient) -> None:
    good = SAMPLE_CSV.read_text(encoding="utf-8").splitlines()[:6]
    bad = ["2026-01-05 09:45:00,10,11,9,12,5", "garbage,1,2,3,4,5"]
    raw = ("\n".join(good + bad) + "\n").encode()
    r = import_sample(client, content=raw)
    assert r.status_code == 201
    body = r.json()
    assert body["dataset"]["rows_accepted"] == 5 and body["rejected_total"] == 2
    assert {x["reason"] for x in body["rejected_preview"]} == {
        "close_outside_range",
        "unparsable_timestamp",
    }
    ds_id = body["dataset"]["id"]
    rep = client.get(f"{V1}/datasets/{ds_id}/quarantine.csv")
    assert rep.status_code == 200 and rep.headers["content-type"].startswith("text/csv")
    assert rep.text.splitlines()[0] == "row_number,reason,message,original_row"
    assert len(rep.text.strip().splitlines()) == 3


def test_missing_bars_are_reported_against_session_grid(client: TestClient) -> None:
    lines = SAMPLE_CSV.read_text(encoding="utf-8").splitlines()
    del lines[10:13]  # drop 3 bars in the middle
    r = import_sample(client, content=("\n".join(lines) + "\n").encode())
    assert r.json()["dataset"]["missing_bars"] == 3


def test_scan_persists_idempotent_signals(client: TestClient) -> None:
    import_sample(client)
    first = scan(client)
    assert first["scan"]["status"] == "COMPLETED"
    assert first["scan"]["bars_evaluated"] == 900
    kinds = [(s["signal_type"], s["side"]) for s in first["signals"]]
    assert kinds.count(("ENTRY", "BUY")) == 4 and kinds.count(("EXIT", "SELL")) == 4
    assert first["scan"]["new_signals"] == 8 and first["data_source"] == "UPLOADED"
    second = scan(client)
    assert second["scan"]["new_signals"] == 0  # same key -> no new rows
    assert [s["id"] for s in second["signals"]] == [s["id"] for s in first["signals"]]
    listed = client.get(f"{V1}/signals", params={"strategy_id": "ema_crossover"}).json()
    assert listed["total"] == 8
    fetched = client.get(f"{V1}/scans/{first['scan']['id']}").json()
    assert len(fetched["signals"]) == 8


def test_different_parameters_make_different_signals(client: TestClient) -> None:
    import_sample(client)
    scan(client)
    other = scan(client, parameters={"fast": 5, "slow": 13})
    assert other["scan"]["new_signals"] == other["scan"]["events_found"] > 0
    assert client.get(f"{V1}/signals").json()["total"] > 8


def test_scan_errors(client: TestClient) -> None:
    def post(**body: object) -> tuple[int, str]:
        payload = {"strategy_id": "ema_crossover", "symbol": "SYNTH", "timeframe": "5m", **body}
        r = client.post(f"{V1}/scans", headers=guard_headers(client), json=payload)
        return r.status_code, r.json().get("code", "")

    assert post() == (404, "unknown_symbol")
    import_sample(client)
    assert post(strategy_id="nope") == (404, "unknown_strategy")
    assert post(timeframe="15m") == (404, "no_candles")
    assert post(timeframe="2m") == (422, "invalid_timeframe")
    assert post(parameters={"fast": 30, "slow": 20}) == (422, "invalid_parameters")
    assert post(parameters={"bogus": 1}) == (422, "invalid_parameters")


def test_incomplete_last_bar_is_excluded_from_signals(
    make_client: Callable[..., TestClient],
) -> None:
    client = make_client()
    import_sample(client)
    with client.app.state.session_factory() as s:  # type: ignore[attr-defined]
        last_ts = s.execute(text("SELECT MAX(ts) FROM candles")).scalar()
    # Clock inside the final bar: it is not complete yet.
    client.app.state.clock = lambda: last_ts + 120  # type: ignore[attr-defined]
    result = scan(client)
    assert result["scan"]["bars_evaluated"] == 899
    assert result["scan"]["dropped_incomplete_bars"] == 1
    assert any("incomplete" in w for w in result["warnings"])
    # Clock after the bar closes: it is included.
    client.app.state.clock = lambda: last_ts + 300  # type: ignore[attr-defined]
    assert scan(client)["scan"]["bars_evaluated"] == 900


def test_chart_has_overlays_markers_label_and_age(client: TestClient) -> None:
    import_sample(client)
    scan(client)
    chart = client.get(f"{V1}/charts/SYNTH/5m", params={"limit": 300}).json()
    assert len(chart["candles"]) == 300
    assert chart["data_source"] == "UPLOADED" and chart["data_age_seconds"] >= 0
    assert set(chart["overlays"]) == {"ema_fast", "ema_slow", "ema_trend"}
    # Overlays are computed on the full history, so the sliced tail has no warm-up gap.
    assert len(chart["overlays"]["ema_trend"]) == 300
    assert chart["markers"] and {m["side"] for m in chart["markers"]} <= {"BUY", "SELL"}
    assert chart["warnings"]  # unknown adjustment status
    assert client.get(f"{V1}/charts/NOPE/5m").status_code == 404
    assert client.get(f"{V1}/charts/SYNTH/9m").status_code == 422


def test_candles_instruments_datasets_strategies_listing(client: TestClient) -> None:
    import_sample(client)
    page = client.get(
        f"{V1}/candles", params={"symbol": "SYNTH", "timeframe": "5m", "limit": 10}
    ).json()
    assert page["total"] == 900 and len(page["items"]) == 10
    assert page["items"][0]["ts"] < page["items"][1]["ts"]
    assert client.get(f"{V1}/instruments", params={"q": "syn"}).json()["total"] == 1
    assert client.get(f"{V1}/datasets").json()["total"] == 1
    strategies = client.get(f"{V1}/strategies").json()
    assert (
        strategies[0]["strategy_id"] == "ema_crossover" and strategies[0]["min_bars_default"] == 22
    )
    assert strategies[0]["source_notes"] and strategies[0]["app_design_extensions"]


def test_audit_events_are_written_and_append_only(client: TestClient) -> None:
    import_sample(client)
    scan(client)
    engine = client.app.state.engine  # type: ignore[attr-defined]
    with engine.begin() as conn:
        actions = [r[0] for r in conn.execute(text("SELECT action FROM audit_events ORDER BY id"))]
        assert actions == ["dataset.import_csv", "scan.run"]
    for sql in ("UPDATE audit_events SET action='x'", "DELETE FROM audit_events"):
        try:
            with engine.begin() as conn:
                conn.execute(text(sql))
        except Exception as exc:
            assert "append-only" in str(exc)
        else:
            raise AssertionError(f"{sql} should have been refused")


def test_candles_and_signals_survive_restart(make_client: Callable[..., TestClient]) -> None:
    first = make_client()
    import_sample(first)
    before = scan(first)["signals"]
    first.__exit__(None, None, None)
    second = make_client()  # new app process on the same database file
    assert second.get(f"{V1}/datasets").json()["total"] == 1
    page = second.get(
        f"{V1}/candles", params={"symbol": "SYNTH", "timeframe": "5m", "limit": 1}
    ).json()
    assert page["total"] == 900
    after = second.get(f"{V1}/signals", params={"limit": 100}).json()
    assert after["total"] == len(before) == 8
    assert scan(second)["scan"]["new_signals"] == 0  # still idempotent after restart


def test_conflicting_overlap_is_quarantined_not_overwritten(client: TestClient) -> None:
    lines = SAMPLE_CSV.read_text(encoding="utf-8").splitlines()
    import_sample(client, content=("\n".join(lines[:21]) + "\n").encode())
    changed = lines[1].split(",")
    changed[4] = f"{float(changed[4]) + 1:.2f}"  # same timestamp, different close (still in range)
    changed[2] = f"{float(changed[2]) + 5:.2f}"
    overlap = [lines[0], ",".join(changed), *lines[21:31]]
    r = import_sample(client, content=("\n".join(overlap) + "\n").encode())
    body = r.json()
    assert r.status_code == 201
    assert body["dataset"]["rows_accepted"] == 10 and body["rejected_total"] == 1
    assert body["rejected_preview"][0]["reason"] == "conflicts_with_stored_candle"
    chart_close = client.get(
        f"{V1}/candles", params={"symbol": "SYNTH", "timeframe": "5m", "limit": 1}
    ).json()
    assert chart_close["items"][0]["close"] == float(lines[1].split(",")[4])
