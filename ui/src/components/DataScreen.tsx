import { type FormEvent, useEffect, useState } from "react";
import { get, postForm } from "../api";
import { errorText, formatAge, formatIst } from "../format";
import type { Dataset, ImportResult, Page } from "../types";

const TF_SECONDS: Record<string, number> = { "5m": 300, "15m": 900, "1h": 3600, "1d": 86400 };

export function DataScreen() {
  const [datasets, setDatasets] = useState<Dataset[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [reloadKey, setReloadKey] = useState(0);
  const [loadedAt, setLoadedAt] = useState(0);
  useEffect(() => {
    let cancelled = false;
    get<Page<Dataset>>("/datasets?limit=200")
      .then((p) => {
        if (cancelled) return;
        setDatasets(p.items);
        setLoadedAt(Math.floor(Date.now() / 1000));
        setLoadError(null);
      })
      .catch((e: unknown) => {
        if (!cancelled) setLoadError(errorText(e));
      });
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const res = await postForm<ImportResult>("/datasets/import-csv", new FormData(e.currentTarget));
      setResult(res);
      setReloadKey((k) => k + 1);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  const nowSeconds = loadedAt;
  return (
    <section aria-labelledby="data-h">
      <h2 id="data-h">Data</h2>
      <form onSubmit={onSubmit} className="card" aria-label="Import candles from CSV">
        <h3>Import candles (CSV)</h3>
        <p className="hint">
          Columns: <code>timestamp,open,high,low,close,volume</code>. Symbol, timeframe, timezone and
          adjustment status are chosen here, never inferred from the file.
        </p>
        <div className="grid">
          <label>
            CSV file
            <input name="file" type="file" accept=".csv,text/csv" required />
          </label>
          <label>
            Symbol (NSE EQ)
            <input name="symbol" required maxLength={32} placeholder="e.g. RELIANCE or SYNTH" />
          </label>
          <label>
            Timeframe
            <select name="timeframe" required defaultValue="">
              <option value="" disabled>
                Choose…
              </option>
              <option>5m</option>
              <option>15m</option>
              <option>1h</option>
              <option>1d</option>
            </select>
          </label>
          <label>
            Timezone of naive timestamps
            <input name="timezone" required defaultValue="Asia/Kolkata" />
          </label>
          <label>
            Adjustment status
            <select name="adjustment_status" required defaultValue="">
              <option value="" disabled>
                Choose…
              </option>
              <option value="adjusted">adjusted</option>
              <option value="unadjusted">unadjusted</option>
              <option value="unknown">unknown</option>
            </select>
          </label>
        </div>
        <button type="submit" disabled={busy}>
          {busy ? "Importing…" : "Import"}
        </button>
      </form>

      {error && (
        <p role="alert" className="error">
          Import failed: {error}
        </p>
      )}
      {result && (
        <div className="card" role="status">
          <h3>Imported dataset #{result.dataset.id}</h3>
          <p>
            {result.dataset.rows_accepted} of {result.dataset.rows_total} rows accepted,{" "}
            {result.dataset.rows_quarantined} quarantined, {result.dataset.missing_bars} missing bars.
          </p>
          {result.warnings.map((w) => (
            <p key={w} className="warn">
              ⚠ {w}
            </p>
          ))}
          {result.rejected_total > 0 && (
            <>
              <ul>
                {result.rejected_preview.map((r) => (
                  <li key={`${r.row_number}-${r.reason}`}>
                    Row {r.row_number}: {r.reason} – {r.message}
                  </li>
                ))}
              </ul>
              <a href={`/api/v1/datasets/${result.dataset.id}/quarantine.csv`}>Download full error report</a>
            </>
          )}
        </div>
      )}

      <h3>Datasets</h3>
      {loadError && (
        <p role="alert" className="error">
          Could not load datasets: {loadError}
        </p>
      )}
      {datasets === null && !loadError && <p>Loading…</p>}
      {datasets?.length === 0 && <p>No datasets yet. Import a CSV above.</p>}
      {datasets && datasets.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>#</th>
                <th>Symbol</th>
                <th>TF</th>
                <th>Source</th>
                <th>Adjustment</th>
                <th>Rows</th>
                <th>Missing bars</th>
                <th>First bar (IST)</th>
                <th>Last bar (IST)</th>
                <th>Age</th>
                <th>Report</th>
              </tr>
            </thead>
            <tbody>
              {datasets.map((d) => {
                const age =
                  d.last_ts === null ? null : Math.max(0, nowSeconds - (d.last_ts + (TF_SECONDS[d.timeframe] ?? 0)));
                return (
                  <tr key={d.id}>
                    <td>{d.id}</td>
                    <td>{d.symbol}</td>
                    <td>{d.timeframe}</td>
                    <td>{d.data_source_label}</td>
                    <td className={d.adjustment_status === "adjusted" ? "" : "warn"}>{d.adjustment_status}</td>
                    <td>
                      {d.rows_accepted}
                      {d.rows_quarantined > 0 ? ` (+${d.rows_quarantined} quarantined)` : ""}
                    </td>
                    <td>{d.missing_bars}</td>
                    <td>{formatIst(d.first_ts)}</td>
                    <td>{formatIst(d.last_ts)}</td>
                    <td>{formatAge(age)}</td>
                    <td>
                      {d.has_quarantine_report ? (
                        <a href={`/api/v1/datasets/${d.id}/quarantine.csv`}>errors.csv</a>
                      ) : (
                        "–"
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
