"""Candle loading helpers shared by scans and charts."""

from __future__ import annotations

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.types import Timeframe
from app.persistence.models import Candle, Instrument


def find_instrument(session: Session, symbol: str) -> Instrument | None:
    return session.scalar(
        select(Instrument).where(
            Instrument.exchange == "NSE",
            Instrument.symbol == symbol.strip().upper(),
            Instrument.series == "EQ",
        )
    )


def load_candles(
    session: Session,
    instrument_id: int,
    timeframe: Timeframe,
    start_ts: int | None = None,
    end_ts: int | None = None,
) -> pd.DataFrame:
    """Candles ascending by bar-open time, with the dataset id that supplied each bar."""
    stmt = select(
        Candle.ts,
        Candle.open,
        Candle.high,
        Candle.low,
        Candle.close,
        Candle.volume,
        Candle.dataset_id,
    ).where(Candle.instrument_id == instrument_id, Candle.timeframe == timeframe.value)
    if start_ts is not None:
        stmt = stmt.where(Candle.ts >= start_ts)
    if end_ts is not None:
        stmt = stmt.where(Candle.ts <= end_ts)
    rows = session.execute(stmt.order_by(Candle.ts)).all()
    return pd.DataFrame(
        {
            "ts": pd.Series([r[0] for r in rows], dtype="int64"),
            "open": pd.Series([r[1] for r in rows], dtype="float64"),
            "high": pd.Series([r[2] for r in rows], dtype="float64"),
            "low": pd.Series([r[3] for r in rows], dtype="float64"),
            "close": pd.Series([r[4] for r in rows], dtype="float64"),
            "volume": pd.Series([r[5] for r in rows], dtype="int64"),
            "dataset_id": pd.Series([r[6] for r in rows], dtype="int64"),
        }
    )


def drop_incomplete_bars(
    frame: pd.DataFrame, timeframe: Timeframe, now_ts: int
) -> tuple[pd.DataFrame, int]:
    """Signals use completed bars only: drop any bar with ``now < open + timeframe``."""
    if frame.empty:
        return frame, 0
    keep = frame["ts"] + timeframe.seconds <= now_ts
    dropped = int((~keep).sum())
    return frame[keep].reset_index(drop=True), dropped
