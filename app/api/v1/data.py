"""Datasets, instruments, candles, strategies, scans, signals and charts."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1 import schemas
from app.api.v1.deps import correlation_id, get_calendar, get_session, now_ts
from app.core.calendar import TradingCalendar
from app.domain.types import Timeframe
from app.persistence.models import Candle, Dataset, Instrument, ScanRun, Signal
from app.services import charts as chart_service
from app.services import datasets as dataset_service
from app.services import scans as scan_service
from app.services.candles import find_instrument
from app.strategies.registry import list_strategies

router = APIRouter()
SessionDep = Annotated[Session, Depends(get_session)]
CalendarDep = Annotated[TradingCalendar, Depends(get_calendar)]


def _dataset_out(ds: Dataset, symbol: str) -> schemas.DatasetOut:
    return schemas.DatasetOut(
        id=ds.id,
        symbol=symbol,
        timeframe=ds.timeframe,
        source=ds.source,
        data_source_label=ds.data_source_label,
        file_name=ds.file_name,
        sha256=ds.sha256,
        timezone=ds.timezone,
        adjustment_status=ds.adjustment_status,
        rows_total=ds.rows_total,
        rows_accepted=ds.rows_accepted,
        rows_quarantined=ds.rows_quarantined,
        rows_duplicate_existing=ds.rows_duplicate_existing,
        first_ts=ds.first_ts,
        last_ts=ds.last_ts,
        missing_bars=ds.missing_bars,
        has_quarantine_report=ds.quarantine_csv is not None,
        created_at=ds.created_at,
    )


@router.get("/strategies", response_model=list[schemas.StrategyOut])
def strategies() -> list[schemas.StrategyOut]:
    out = []
    for s in list_strategies():
        m = s.meta
        out.append(
            schemas.StrategyOut(
                strategy_id=m.strategy_id,
                version=m.version,
                title=m.title,
                description=m.description,
                source=m.source,
                source_notes=list(m.source_notes),
                signal_types=list(m.signal_types),
                supported_timeframes=[t.value for t in m.supported_timeframes],
                disabled_timeframes=dict(m.disabled_timeframes),
                default_parameters=dict(m.default_parameters),
                app_design_extensions=list(m.app_design_extensions),
                min_bars_default=s.min_bars(s.resolve_parameters(None)),
            )
        )
    return out


@router.get("/instruments", response_model=schemas.Page[schemas.InstrumentOut])
def instruments(
    session: SessionDep,
    q: str | None = Query(default=None, max_length=32),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> schemas.Page[schemas.InstrumentOut]:
    stmt = select(Instrument)
    if q:
        stmt = stmt.where(Instrument.symbol.contains(q.strip().upper()))
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = session.scalars(stmt.order_by(Instrument.symbol).limit(limit).offset(offset)).all()
    return schemas.Page(
        items=[schemas.InstrumentOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/datasets", response_model=schemas.Page[schemas.DatasetOut])
def list_datasets(
    session: SessionDep,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> schemas.Page[schemas.DatasetOut]:
    total = session.scalar(select(func.count()).select_from(Dataset)) or 0
    rows = session.execute(
        select(Dataset, Instrument.symbol)
        .join(Instrument, Instrument.id == Dataset.instrument_id)
        .order_by(Dataset.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return schemas.Page(
        items=[_dataset_out(ds, sym) for ds, sym in rows], total=total, limit=limit, offset=offset
    )


@router.get("/datasets/{dataset_id}", response_model=schemas.DatasetOut)
def get_dataset(dataset_id: int, session: SessionDep) -> schemas.DatasetOut:
    row = session.execute(
        select(Dataset, Instrument.symbol)
        .join(Instrument, Instrument.id == Dataset.instrument_id)
        .where(Dataset.id == dataset_id)
    ).first()
    if row is None:
        raise HTTPException(404, "dataset not found")
    return _dataset_out(row[0], row[1])


@router.get("/datasets/{dataset_id}/quarantine.csv")
def dataset_quarantine(dataset_id: int, session: SessionDep) -> Response:
    ds = session.get(Dataset, dataset_id)
    if ds is None:
        raise HTTPException(404, "dataset not found")
    if ds.quarantine_csv is None:
        raise HTTPException(404, "this dataset has no quarantined rows")
    return Response(
        ds.quarantine_csv,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="dataset_{ds.id}_quarantine.csv"'},
    )


@router.post("/datasets/import-csv", response_model=schemas.ImportResult, status_code=201)
async def import_csv(
    request: Request,
    session: SessionDep,
    calendar: CalendarDep,
    file: Annotated[UploadFile, File()],
    symbol: Annotated[str, Form()],
    timeframe: Annotated[str, Form()],
    adjustment_status: Annotated[str, Form()],
    timezone: Annotated[str, Form()] = "Asia/Kolkata",
) -> schemas.ImportResult:
    raw = await file.read(dataset_service.MAX_UPLOAD_BYTES + 1)
    outcome = dataset_service.import_csv(
        session,
        calendar,
        raw=raw,
        file_name=file.filename,
        symbol=symbol,
        timeframe=timeframe,
        timezone_name=timezone,
        adjustment_status=adjustment_status,
        now_ts=now_ts(request),
        correlation_id=correlation_id(request),
    )
    return schemas.ImportResult(
        dataset=_dataset_out(outcome.dataset, symbol.strip().upper()),
        rejected_preview=[
            schemas.RejectedRow(row_number=r.row_number, reason=r.reason, message=r.message)
            for r in outcome.rejections[:50]
        ],
        rejected_total=len(outcome.rejections),
        warnings=outcome.warnings,
    )


@router.get("/candles", response_model=schemas.Page[schemas.CandleOut])
def candles(
    session: SessionDep,
    symbol: str,
    timeframe: str,
    start: int | None = Query(default=None, ge=0),
    end: int | None = Query(default=None, ge=0),
    limit: int = Query(default=500, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
) -> schemas.Page[schemas.CandleOut]:
    try:
        tf = Timeframe(timeframe)
    except ValueError:
        raise HTTPException(
            422, f"timeframe must be one of {[t.value for t in Timeframe]}"
        ) from None
    inst = find_instrument(session, symbol)
    if inst is None:
        raise HTTPException(404, f"No stored data for symbol {symbol!r}")
    stmt = select(Candle).where(Candle.instrument_id == inst.id, Candle.timeframe == tf.value)
    if start is not None:
        stmt = stmt.where(Candle.ts >= start)
    if end is not None:
        stmt = stmt.where(Candle.ts <= end)
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = session.scalars(stmt.order_by(Candle.ts).limit(limit).offset(offset)).all()
    return schemas.Page(
        items=[
            schemas.CandleOut(
                ts=r.ts,
                open=r.open,
                high=r.high,
                low=r.low,
                close=r.close,
                volume=r.volume,
                dataset_id=r.dataset_id,
            )
            for r in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


def _signal_outs(rows: list[Signal]) -> list[schemas.SignalOut]:
    return [schemas.SignalOut.model_validate(r) for r in rows]


@router.post("/scans", response_model=schemas.ScanResult, status_code=201)
def create_scan(
    body: schemas.ScanRequest, request: Request, session: SessionDep
) -> schemas.ScanResult:
    outcome = scan_service.run_scan(
        session,
        strategy_id=body.strategy_id,
        symbol=body.symbol,
        timeframe=body.timeframe,
        parameters=body.parameters,
        now_ts=now_ts(request),
        correlation_id=correlation_id(request),
    )
    return schemas.ScanResult(
        scan=schemas.ScanRunOut.model_validate(outcome.run),
        symbol=body.symbol.strip().upper(),
        signals=_signal_outs(outcome.signals),
        warnings=outcome.warnings,
        data_source="UPLOADED",
        last_bar_ts=outcome.last_bar_ts,
        data_age_seconds=outcome.data_age_seconds,
    )


@router.get("/scans/{scan_id}", response_model=schemas.ScanResult)
def get_scan(scan_id: int, request: Request, session: SessionDep) -> schemas.ScanResult:
    run = session.get(ScanRun, scan_id)
    if run is None:
        raise HTTPException(404, "scan not found")
    inst = session.get(Instrument, run.instrument_id)
    rows = session.scalars(
        select(Signal).where(Signal.scan_run_id == run.id).order_by(Signal.bar_open_ts, Signal.id)
    ).all()
    return schemas.ScanResult(
        scan=schemas.ScanRunOut.model_validate(run),
        symbol=inst.symbol if inst else "",
        signals=_signal_outs(list(rows)),
        warnings=[],
        data_source="UPLOADED",
        last_bar_ts=None,
        data_age_seconds=None,
    )


@router.get("/signals", response_model=schemas.Page[schemas.SignalOut])
def signals(
    session: SessionDep,
    strategy_id: str | None = None,
    symbol: str | None = None,
    timeframe: str | None = None,
    signal_type: str | None = None,
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> schemas.Page[schemas.SignalOut]:
    stmt = select(Signal)
    if strategy_id:
        stmt = stmt.where(Signal.strategy_id == strategy_id)
    if symbol:
        stmt = stmt.where(Signal.symbol == symbol.strip().upper())
    if timeframe:
        stmt = stmt.where(Signal.timeframe == timeframe)
    if signal_type:
        stmt = stmt.where(Signal.signal_type == signal_type)
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = session.scalars(
        stmt.order_by(Signal.bar_open_ts.desc(), Signal.id.desc()).limit(limit).offset(offset)
    ).all()
    return schemas.Page(items=_signal_outs(list(rows)), total=total, limit=limit, offset=offset)


@router.get("/charts/{instrument}/{timeframe}")
def chart(
    instrument: str,
    timeframe: str,
    request: Request,
    session: SessionDep,
    limit: int = Query(default=1500, ge=10, le=chart_service.MAX_BARS),
) -> dict[str, object]:
    return chart_service.build_chart(
        session, symbol=instrument, timeframe=timeframe, limit=limit, now_ts=now_ts(request)
    )
