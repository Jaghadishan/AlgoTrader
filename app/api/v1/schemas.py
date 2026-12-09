"""Pydantic request/response schemas (API boundary only)."""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class InstrumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    exchange: str
    symbol: str
    series: str
    name: str | None


class DatasetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    symbol: str
    timeframe: str
    source: str
    data_source_label: str
    file_name: str | None
    sha256: str
    timezone: str
    adjustment_status: str
    rows_total: int
    rows_accepted: int
    rows_quarantined: int
    rows_duplicate_existing: int
    first_ts: int | None
    last_ts: int | None
    missing_bars: int
    has_quarantine_report: bool
    created_at: int


class RejectedRow(BaseModel):
    row_number: int
    reason: str
    message: str


class ImportResult(BaseModel):
    dataset: DatasetOut
    rejected_preview: list[RejectedRow]
    rejected_total: int
    warnings: list[str]


class CandleOut(BaseModel):
    ts: int
    open: float
    high: float
    low: float
    close: float
    volume: int
    dataset_id: int


class StrategyOut(BaseModel):
    strategy_id: str
    version: str
    title: str
    description: str
    source: str
    source_notes: list[str]
    signal_types: list[str]
    supported_timeframes: list[str]
    disabled_timeframes: dict[str, str]
    default_parameters: dict[str, Any]
    app_design_extensions: list[str]
    min_bars_default: int


class ScanRequest(BaseModel):
    strategy_id: str = Field(min_length=1, max_length=64)
    symbol: str = Field(min_length=1, max_length=32)
    timeframe: str
    parameters: dict[str, Any] | None = None


class SignalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    strategy_id: str
    strategy_version: str
    parameters_hash: str
    symbol: str
    timeframe: str
    signal_type: str
    side: str
    bar_open_ts: int
    bar_index: int
    reference_price: float
    indicator_values: dict[str, Any]
    parameters: dict[str, Any]
    is_completed_bar: bool
    data_source: str
    dataset_id: int | None
    scan_run_id: int | None
    notes: str
    created_at: int


class ScanRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    strategy_id: str
    strategy_version: str
    parameters_hash: str
    parameters: dict[str, Any]
    timeframe: str
    bars_evaluated: int
    events_found: int
    new_signals: int
    dropped_incomplete_bars: int
    status: str
    created_at: int


class ScanResult(BaseModel):
    scan: ScanRunOut
    symbol: str
    signals: list[SignalOut]
    warnings: list[str]
    data_source: str
    last_bar_ts: int | None
    data_age_seconds: int | None
