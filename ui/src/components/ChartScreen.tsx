import {
  CandlestickSeries,
  type CandlestickData,
  ColorType,
  HistogramSeries,
  LineSeries,
  type SeriesMarker,
  type Time,
  createChart,
  createSeriesMarkers,
} from "lightweight-charts";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { get } from "../api";
import { errorText } from "../format";
import type { Chart, Instrument, Page } from "../types";
import { SourceLabel } from "./SourceLabel";

// The chart axis shows UTC; shift by +05:30 so the axis reads in IST.
const IST_OFFSET = 19800;
const t = (s: number) => (s + IST_OFFSET) as Time;

function ChartCanvas({ chart }: { chart: Chart }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const api = createChart(el, {
      height: 460,
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "#ffffff" }, textColor: "#222" },
      timeScale: { timeVisible: true, secondsVisible: false },
    });
    const candles = api.addSeries(CandlestickSeries, {});
    candles.setData(
      chart.candles.map<CandlestickData>((c) => ({ time: t(c.time), open: c.open, high: c.high, low: c.low, close: c.close })),
    );
    const volume = api.addSeries(HistogramSeries, { priceFormat: { type: "volume" }, priceScaleId: "vol" });
    volume.priceScale().applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });
    volume.setData(chart.candles.map((c) => ({ time: t(c.time), value: c.volume, color: c.close >= c.open ? "#26a69a55" : "#ef535055" })));
    const lines: [keyof Chart["overlays"], string, string][] = [
      ["ema_fast", "#0b8793", "EMA fast"],
      ["ema_slow", "#d63031", "EMA slow"],
      ["ema_trend", "#192a56", "EMA trend (plotted only)"],
    ];
    for (const [key, color, title] of lines) {
      const s = api.addSeries(LineSeries, { color, lineWidth: 2, title, priceLineVisible: false });
      s.setData(chart.overlays[key].map((p) => ({ time: t(p.time), value: p.value })));
    }
    const markers: SeriesMarker<Time>[] = chart.markers.map((m) => ({
      time: t(m.time),
      position: m.side === "BUY" ? "belowBar" : "aboveBar",
      shape: m.side === "BUY" ? "arrowUp" : "arrowDown",
      color: m.side === "BUY" ? "#00a86b" : "#d63031",
      text: m.label,
    }));
    createSeriesMarkers(candles, markers);
    api.timeScale().fitContent();
    return () => api.remove();
  }, [chart]);
  return <div ref={ref} className="chart" data-testid="chart-canvas" />;
}

type Outcome = { key: string; chart?: Chart; error?: string };

export function ChartScreen(props: { initial?: { symbol: string; timeframe: string } }) {
  const [symbols, setSymbols] = useState<string[]>([]);
  const [symbolsError, setSymbolsError] = useState<string | null>(null);
  const [request, setRequest] = useState<{ symbol: string; timeframe: string; nonce: number } | null>(
    props.initial ? { ...props.initial, nonce: 0 } : null,
  );
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const initSymbol = props.initial?.symbol;
  const initTf = props.initial?.timeframe;

  useEffect(() => {
    get<Page<Instrument>>("/instruments?limit=200")
      .then((p) => setSymbols(p.items.map((i) => i.symbol)))
      .catch((e: unknown) => setSymbolsError(errorText(e)));
  }, []);

  const requestKey = request ? `${request.symbol}|${request.timeframe}|${request.nonce}` : null;
  useEffect(() => {
    if (!request || !requestKey) return;
    let cancelled = false;
    get<Chart>(`/charts/${encodeURIComponent(request.symbol)}/${encodeURIComponent(request.timeframe)}?limit=1500`)
      .then((chart) => {
        if (!cancelled) setOutcome({ key: requestKey, chart });
      })
      .catch((e: unknown) => {
        if (!cancelled) setOutcome({ key: requestKey, error: errorText(e) });
      });
    return () => {
      cancelled = true;
    };
  }, [request, requestKey]);

  const busy = requestKey !== null && outcome?.key !== requestKey;
  const chart = outcome?.key === requestKey ? outcome?.chart : undefined;
  const error = symbolsError ?? (outcome?.key === requestKey ? outcome?.error : undefined) ?? null;

  function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    setRequest((prev) => ({ symbol: String(f.get("symbol")), timeframe: String(f.get("timeframe")), nonce: (prev?.nonce ?? 0) + 1 }));
  }

  return (
    <section aria-labelledby="chart-h">
      <h2 id="chart-h">Chart</h2>
      <form onSubmit={onSubmit} className="card inline" aria-label="Choose chart">
        <label>
          Symbol
          <select name="symbol" required defaultValue={initSymbol ?? ""} key={symbols.join(",")}>
            <option value="" disabled>
              {symbols.length ? "Choose…" : "Import data first"}
            </option>
            {symbols.map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </label>
        <label>
          Timeframe
          <select name="timeframe" required defaultValue={initTf ?? "5m"}>
            <option>5m</option>
            <option>15m</option>
            <option>1h</option>
            <option>1d</option>
          </select>
        </label>
        <button type="submit" disabled={busy}>
          {busy ? "Loading…" : "Show chart"}
        </button>
      </form>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      {!chart && !error && !busy && <p>Pick a symbol and timeframe to draw the chart.</p>}
      {chart && (
        <>
          <SourceLabel source={chart.data_source} lastBarTs={chart.last_bar_ts} ageSeconds={chart.data_age_seconds} />
          {chart.warnings.map((w) => (
            <p key={w} className="warn">
              ⚠ {w}
            </p>
          ))}
          <p className="hint">
            EMA {String(chart.parameters.fast)}/{String(chart.parameters.slow)} markers come from saved scans (run the Scanner
            first). Axis times are IST.
          </p>
          {chart.markers.length === 0 && (
            <p className="warn" data-testid="no-signals">
              No saved signals for {chart.symbol} {chart.timeframe}. Run the Scanner on this symbol and timeframe to
              see entry and exit markers.
            </p>
          )}
          <ChartCanvas chart={chart} />
        </>
      )}
    </section>
  );
}
