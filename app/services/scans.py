"""Scan service: run a strategy on stored candles and persist signals idempotently."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.domain.types import Event, Timeframe
from app.persistence.models import ScanRun, Signal
from app.services import audit
from app.services.candles import drop_incomplete_bars, find_instrument, load_candles
from app.services.datasets import SOURCE_LABEL_UPLOADED, ImportRejected
from app.strategies.registry import get_strategy


def parameters_hash(parameters: Mapping[str, Any]) -> str:
    canonical = json.dumps(parameters, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class ScanOutcome:
    run: ScanRun
    events: list[Event]
    signals: list[Signal]
    warnings: list[str]
    last_bar_ts: int | None
    data_age_seconds: int | None


def run_scan(
    session: Session,
    *,
    strategy_id: str,
    symbol: str,
    timeframe: str,
    parameters: Mapping[str, Any] | None,
    now_ts: int,
    correlation_id: str | None = None,
) -> ScanOutcome:
    try:
        strategy = get_strategy(strategy_id)
    except KeyError:
        raise ImportRejected(404, "unknown_strategy", f"Unknown strategy {strategy_id!r}") from None
    try:
        tf = Timeframe(timeframe)
    except ValueError:
        raise ImportRejected(
            422, "invalid_timeframe", f"timeframe must be one of {[t.value for t in Timeframe]}"
        ) from None
    if tf not in strategy.meta.supported_timeframes:
        reason = strategy.meta.disabled_timeframes.get(tf.value, "not supported")
        raise ImportRejected(
            422, "timeframe_not_supported", f"{strategy_id} on {tf.value}: {reason}"
        )
    try:
        params = strategy.resolve_parameters(parameters)
    except ValueError as exc:
        raise ImportRejected(422, "invalid_parameters", str(exc)) from None
    inst = find_instrument(session, symbol)
    if inst is None:
        raise ImportRejected(404, "unknown_symbol", f"No stored data for symbol {symbol!r}")

    candles = load_candles(session, inst.id, tf)
    if candles.empty:
        raise ImportRejected(404, "no_candles", f"No {tf.value} candles stored for {inst.symbol}")
    candles, dropped = drop_incomplete_bars(candles, tf, now_ts)
    warnings: list[str] = []
    if dropped:
        warnings.append(
            f"{dropped} incomplete bar(s) were excluded (signals use completed bars only)."
        )

    p_hash = parameters_hash(params)
    status = "COMPLETED"
    events: list[Event] = []
    min_bars = strategy.min_bars(params)
    if len(candles) < min_bars:
        status = "INSUFFICIENT_DATA"
        warnings.append(f"Need at least {min_bars} completed bars; have {len(candles)}.")
    else:
        events = strategy.evaluate(candles, inst.symbol, tf, params)

    dataset_by_ts = dict(zip(candles["ts"].tolist(), candles["dataset_id"].tolist(), strict=True))
    run = ScanRun(
        strategy_id=strategy.meta.strategy_id,
        strategy_version=strategy.meta.version,
        parameters_hash=p_hash,
        parameters=dict(params),
        instrument_id=inst.id,
        timeframe=tf.value,
        bars_evaluated=len(candles),
        events_found=len(events),
        new_signals=0,
        dropped_incomplete_bars=dropped,
        status=status,
        created_at=now_ts,
    )
    session.add(run)
    session.flush()

    new_count = 0
    for ev in events:
        values = {
            "strategy_id": ev.strategy_id,
            "strategy_version": ev.strategy_version,
            "parameters_hash": p_hash,
            "instrument_id": inst.id,
            "symbol": ev.symbol,
            "timeframe": ev.timeframe,
            "signal_type": ev.signal_type.value,
            "side": ev.side.value,
            "bar_open_ts": ev.bar_open_ts,
            "bar_index": ev.bar_index,
            "reference_price": ev.reference_price,
            "indicator_values": ev.indicator_values,
            "parameters": ev.parameters,
            "is_completed_bar": ev.is_completed_bar,
            "data_source": SOURCE_LABEL_UPLOADED,
            "dataset_id": dataset_by_ts.get(ev.bar_open_ts),
            "scan_run_id": run.id,
            "notes": ev.notes,
            "created_at": now_ts,
        }
        # Idempotent: the unique key makes a repeated scan a no-op for existing signals.
        result = session.execute(
            sqlite_insert(Signal).values(**values).on_conflict_do_nothing().returning(Signal.id)
        )
        if result.first() is not None:
            new_count += 1
    run.new_signals = new_count

    keys = [(e.bar_open_ts, e.signal_type.value, e.side.value) for e in events]
    signals = _load_signals(session, inst.id, tf.value, strategy.meta.strategy_id, p_hash, keys)
    last_ts = int(candles["ts"].iloc[-1]) if not candles.empty else None
    audit.record(
        session,
        ts=now_ts,
        action="scan.run",
        entity_type="scan_run",
        entity_id=run.id,
        correlation_id=correlation_id,
        details={
            "strategy_id": strategy.meta.strategy_id,
            "symbol": inst.symbol,
            "timeframe": tf.value,
            "events": len(events),
            "new_signals": new_count,
            "status": status,
        },
    )
    session.commit()
    age = None if last_ts is None else max(0, now_ts - (last_ts + tf.seconds))
    return ScanOutcome(run, events, signals, warnings, last_ts, age)


def _load_signals(
    session: Session,
    instrument_id: int,
    timeframe: str,
    strategy_id: str,
    p_hash: str,
    keys: list[tuple[int, str, str]],
) -> list[Signal]:
    if not keys:
        return []
    wanted = set(keys)
    rows = session.scalars(
        select(Signal)
        .where(
            Signal.instrument_id == instrument_id,
            Signal.timeframe == timeframe,
            Signal.strategy_id == strategy_id,
            Signal.parameters_hash == p_hash,
            Signal.bar_open_ts.in_({k[0] for k in keys}),
        )
        .order_by(Signal.bar_open_ts, Signal.id)
    )
    return [s for s in rows if (s.bar_open_ts, s.signal_type, s.side) in wanted]
