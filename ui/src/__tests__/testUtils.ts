import { vi } from "vitest";

type Handler = (url: string, init?: RequestInit) => unknown;

/** Install a fetch mock; handlers are matched by URL substring, first match wins. */
export function mockFetch(routes: Record<string, unknown | Handler>, status = 200) {
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    for (const [needle, value] of Object.entries(routes)) {
      if (url.includes(needle)) {
        const body = typeof value === "function" ? (value as Handler)(url, init) : value;
        const isErr = body !== null && typeof body === "object" && "__status" in (body as object);
        const code = isErr ? Number((body as { __status: number }).__status) : status;
        return new Response(JSON.stringify(isErr ? (body as { body: unknown }).body : body), {
          status: code,
          headers: { "Content-Type": "application/json" },
        });
      }
    }
    return new Response(JSON.stringify({ code: "not_found", message: `no mock for ${url}` }), { status: 404 });
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

export const health = {
  features: { live_orders_enabled: false, order_routing: "DISABLED", trading_mode: "PAPER" },
  database: { status: "ok" },
  version: "0.0.1",
};

export const dataset = {
  id: 1,
  symbol: "SYNTH",
  timeframe: "5m",
  data_source_label: "UPLOADED",
  file_name: "SYNTHETIC_DEMO_5m.csv",
  timezone: "Asia/Kolkata",
  adjustment_status: "unknown",
  rows_total: 900,
  rows_accepted: 898,
  rows_quarantined: 2,
  rows_duplicate_existing: 0,
  first_ts: 1767584700,
  last_ts: 1767600000,
  missing_bars: 0,
  has_quarantine_report: true,
  created_at: 1767700000,
};

export const strategy = {
  strategy_id: "ema_crossover",
  version: "1.0.0",
  title: "EMA crossover (9/21)",
  description: "Buy when EMA(9) crosses above EMA(21).",
  source: "W1-B",
  source_notes: ["EMA(50) is plotted only."],
  signal_types: ["ENTRY", "EXIT"],
  supported_timeframes: ["5m", "15m", "1h", "1d"],
  default_parameters: { fast: 9, slow: 21, trend: 50, allow_short: false, ema50_buy_filter: false },
  app_design_extensions: ["ema50_buy_filter (off by default): app design."],
  min_bars_default: 22,
};
