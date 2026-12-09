import { type FormEvent, useEffect, useState } from "react";
import { get, postJson } from "../api";
import { errorText, formatIst } from "../format";
import type { Instrument, Page, ScanResult, Signal, Strategy } from "../types";
import { SourceLabel } from "./SourceLabel";

function SignalTable({ rows }: { rows: Signal[] }) {
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Bar open (IST)</th>
            <th>Type</th>
            <th>Side</th>
            <th>Reference price</th>
            <th>EMA fast</th>
            <th>EMA slow</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((s) => (
            <tr key={s.id}>
              <td>{formatIst(s.bar_open_ts)}</td>
              <td>
                <span className={`badge ${s.signal_type.toLowerCase()}`}>{s.signal_type}</span>
              </td>
              <td>{s.side}</td>
              <td>{s.reference_price.toFixed(2)}</td>
              <td>{s.indicator_values.ema_fast?.toFixed(2) ?? "–"}</td>
              <td>{s.indicator_values.ema_slow?.toFixed(2) ?? "–"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function ScannerScreen(props: { onOpenChart: (symbol: string, timeframe: string) => void }) {
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [symbols, setSymbols] = useState<string[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [result, setResult] = useState<ScanResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    Promise.all([get<Strategy[]>("/strategies"), get<Page<Instrument>>("/instruments?limit=200")])
      .then(([s, i]) => {
        setStrategies(s);
        setSymbols(i.items.map((x) => x.symbol));
      })
      .catch((e: unknown) => setLoadError(errorText(e)));
  }, []);

  const strategy = strategies[0];

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!strategy) return;
    const f = new FormData(e.currentTarget);
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const res = await postJson<ScanResult>("/scans", {
        strategy_id: strategy.strategy_id,
        symbol: String(f.get("symbol")),
        timeframe: String(f.get("timeframe")),
        parameters: {
          fast: Number(f.get("fast")),
          slow: Number(f.get("slow")),
          trend: Number(f.get("trend")),
          allow_short: f.get("allow_short") === "on",
          ema50_buy_filter: f.get("ema50_buy_filter") === "on",
        },
      });
      setResult(res);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  const hits = result?.signals.filter((s) => s.signal_type === "SCANNER_HIT") ?? [];
  const events = result?.signals.filter((s) => s.signal_type === "ENTRY" || s.signal_type === "EXIT") ?? [];
  const d = strategy?.default_parameters;

  return (
    <section aria-labelledby="scan-h">
      <h2 id="scan-h">Scanner</h2>
      {loadError && (
        <p role="alert" className="error">
          Could not load strategies: {loadError}
        </p>
      )}
      {!strategy && !loadError && <p>Loading…</p>}
      {strategy && d && (
        <form onSubmit={onSubmit} className="card" aria-label="Run scan">
          <h3>
            {strategy.title} <small>v{strategy.version}</small>
          </h3>
          <p>{strategy.description}</p>
          <details>
            <summary>Source notes and app-design extensions</summary>
            <ul>
              {strategy.source_notes.map((n) => (
                <li key={n}>{n}</li>
              ))}
            </ul>
            <p className="hint">App design (not source):</p>
            <ul>
              {strategy.app_design_extensions.map((n) => (
                <li key={n}>{n}</li>
              ))}
            </ul>
          </details>
          <div className="grid">
            <label>
              Symbol
              <select name="symbol" required defaultValue="">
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
              <select name="timeframe" required defaultValue="">
                <option value="" disabled>
                  Choose…
                </option>
                {strategy.supported_timeframes.map((t) => (
                  <option key={t}>{t}</option>
                ))}
              </select>
            </label>
            <label>
              Fast EMA
              <input name="fast" type="number" min={1} defaultValue={Number(d.fast)} required />
            </label>
            <label>
              Slow EMA
              <input name="slow" type="number" min={1} defaultValue={Number(d.slow)} required />
            </label>
            <label>
              Trend EMA (plotted only)
              <input name="trend" type="number" min={1} defaultValue={Number(d.trend)} required />
            </label>
            <label className="check">
              <input name="ema50_buy_filter" type="checkbox" /> Buy only above trend EMA (app design)
            </label>
            <label className="check">
              <input name="allow_short" type="checkbox" /> Emit short entries (app design)
            </label>
          </div>
          <button type="submit" disabled={busy || symbols.length === 0}>
            {busy ? "Scanning…" : "Run scan"}
          </button>
        </form>
      )}
      {error && (
        <p role="alert" className="error">
          Scan failed: {error}
        </p>
      )}
      {result && (
        <div className="card" role="status">
          <h3>
            Result for {result.symbol} <small>scan #{result.scan.id}</small>
          </h3>
          <SourceLabel source={result.data_source} lastBarTs={result.last_bar_ts} ageSeconds={result.data_age_seconds} />
          <p>
            Status {result.scan.status}; {result.scan.bars_evaluated} completed bars evaluated;{" "}
            {result.scan.new_signals} new signal(s) saved ({result.scan.events_found} found).
          </p>
          {result.warnings.map((w) => (
            <p key={w} className="warn">
              ⚠ {w}
            </p>
          ))}
          <h4>Entry / exit events</h4>
          {events.length === 0 ? <p>None.</p> : <SignalTable rows={events} />}
          <h4>Scanner hits (not trade signals)</h4>
          {hits.length === 0 ? <p>None. This strategy emits entry/exit events only.</p> : <SignalTable rows={hits} />}
          <button type="button" onClick={() => props.onOpenChart(result.symbol, result.signals[0]?.timeframe ?? "5m")}>
            Open chart
          </button>
        </div>
      )}
    </section>
  );
}
