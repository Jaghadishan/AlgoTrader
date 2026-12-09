import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { Banner } from "../components/Banner";
import { DataScreen } from "../components/DataScreen";
import { ScannerScreen } from "../components/ScannerScreen";
import { dataset, health, mockFetch, strategy } from "./testUtils";

const chartPayload = {
  symbol: "SYNTH",
  timeframe: "5m",
  data_source: "UPLOADED",
  last_bar_ts: 1767600000,
  data_age_seconds: 7200,
  adjustment_statuses: ["unknown"],
  warnings: ["Adjustment status is unknown or unadjusted for some data."],
  candles: [{ time: 1767584700, open: 1, high: 2, low: 0.5, close: 1.5, volume: 10 }],
  overlays: { ema_fast: [], ema_slow: [], ema_trend: [] },
  markers: [{ time: 1767584700, signal_type: "ENTRY", side: "BUY", price: 1.5, label: "ENTRY BUY" }],
  parameters: { fast: 9, slow: 21, trend: 50 },
};

const seriesApi = { setData: vi.fn(), priceScale: () => ({ applyOptions: vi.fn() }) };
const createChart = vi.fn(() => ({
  addSeries: () => seriesApi,
  timeScale: () => ({ fitContent: vi.fn() }),
  remove: vi.fn(),
}));
const createSeriesMarkers = vi.fn();
vi.mock("lightweight-charts", () => ({
  createChart: (...a: unknown[]) => (createChart as (...x: unknown[]) => unknown)(...a),
  createSeriesMarkers: (...a: unknown[]) => createSeriesMarkers(...a),
  CandlestickSeries: "candles",
  HistogramSeries: "hist",
  LineSeries: "line",
  ColorType: { Solid: "solid" },
}));

beforeEach(() => {
  document.head.innerHTML = '<meta name="springpad-token" content="tok-123" />';
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

describe("banner", () => {
  it("shows PAPER mode and DISABLED order routing", async () => {
    mockFetch({ "/health": health });
    render(<Banner />);
    expect(await screen.findByText(/mode PAPER/)).toBeInTheDocument();
    expect(screen.getByText(/order routing DISABLED/)).toBeInTheDocument();
  });
  it("flags an unreachable backend", async () => {
    mockFetch({}, 500);
    render(<Banner />);
    expect(await screen.findByText(/backend unreachable/)).toBeInTheDocument();
  });
});

describe("data screen", () => {
  it("lists datasets with source label, adjustment warning and error report link", async () => {
    mockFetch({ "/datasets?": { items: [dataset], total: 1, limit: 200, offset: 0 } });
    render(<DataScreen />);
    const row = (await screen.findByText("SYNTH")).closest("tr") as HTMLElement;
    expect(within(row).getByText("UPLOADED")).toBeInTheDocument();
    expect(within(row).getByText("unknown")).toHaveClass("warn");
    expect(within(row).getByRole("link", { name: "errors.csv" })).toHaveAttribute(
      "href",
      "/api/v1/datasets/1/quarantine.csv",
    );
  });
  it("has an empty state and an error state", async () => {
    mockFetch({ "/datasets?": { items: [], total: 0, limit: 200, offset: 0 } });
    render(<DataScreen />);
    expect(await screen.findByText(/No datasets yet/)).toBeInTheDocument();
    cleanup();
    mockFetch({ "/datasets?": { __status: 500, body: { code: "internal_error", message: "Internal error" } } });
    render(<DataScreen />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Internal error (internal_error)");
  });
  it("makes timeframe and adjustment status an explicit choice", async () => {
    mockFetch({ "/datasets?": { items: [], total: 0, limit: 200, offset: 0 } });
    render(<DataScreen />);
    await screen.findByText(/No datasets yet/);
    const adj = screen.getByLabelText("Adjustment status") as HTMLSelectElement;
    expect(adj.value).toBe("");
    expect(adj.required).toBe(true);
    expect((screen.getByLabelText("Timeframe") as HTMLSelectElement).value).toBe("");
  });
  it("sends the launch token, shows structured import errors", async () => {
    const fetchMock = mockFetch({
      "/datasets/import-csv": {
        __status: 422,
        body: { code: "missing_columns", message: "Missing required column(s): volume" },
      },
      "/datasets?": { items: [], total: 0, limit: 200, offset: 0 },
    });
    const user = userEvent.setup();
    render(<DataScreen />);
    await screen.findByText(/No datasets yet/);
    await user.upload(screen.getByLabelText("CSV file"), new File(["x"], "a.csv", { type: "text/csv" }));
    await user.type(screen.getByLabelText("Symbol (NSE EQ)"), "SYNTH");
    await user.selectOptions(screen.getByLabelText("Timeframe"), "5m");
    await user.selectOptions(screen.getByLabelText("Adjustment status"), "unknown");
    // jsdom does not see files set by user-event for `required` validation; submit directly.
    fireEvent.submit(screen.getByRole("form", { name: "Import candles from CSV" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Missing required column(s): volume (missing_columns)");
    const call = fetchMock.mock.calls.find(([u]) => String(u).includes("import-csv"));
    expect((call?.[1]?.headers as Record<string, string>)["X-Springpad-Token"]).toBe("tok-123");
  });
});

describe("scanner screen", () => {
  const signals = [
    { id: 1, strategy_id: "ema_crossover", strategy_version: "1.0.0", symbol: "SYNTH", timeframe: "5m", signal_type: "ENTRY", side: "BUY", bar_open_ts: 1767584700, reference_price: 100.5, indicator_values: { ema_fast: 101, ema_slow: 100 } },
    { id: 2, strategy_id: "ema_crossover", strategy_version: "1.0.0", symbol: "SYNTH", timeframe: "5m", signal_type: "EXIT", side: "SELL", bar_open_ts: 1767590000, reference_price: 99.5, indicator_values: { ema_fast: 99, ema_slow: 100 } },
  ];
  it("runs a scan and keeps entry/exit events apart from scanner hits, with source label and age", async () => {
    mockFetch({
      "/strategies": [strategy],
      "/instruments": { items: [{ id: 1, symbol: "SYNTH" }], total: 1, limit: 200, offset: 0 },
      "/scans": {
        scan: { id: 5, status: "COMPLETED", bars_evaluated: 900, events_found: 2, new_signals: 2 },
        symbol: "SYNTH",
        signals,
        warnings: ["1 incomplete bar(s) were excluded (signals use completed bars only)."],
        data_source: "UPLOADED",
        last_bar_ts: 1767600000,
        data_age_seconds: 3600,
      },
    });
    const user = userEvent.setup();
    render(<ScannerScreen onOpenChart={() => {}} />);
    await screen.findByText(/EMA crossover/);
    await user.selectOptions(await screen.findByLabelText("Symbol"), "SYNTH");
    await user.selectOptions(screen.getByLabelText("Timeframe"), "5m");
    await user.click(screen.getByRole("button", { name: "Run scan" }));
    expect(await screen.findByRole("heading", { name: "Entry / exit events" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Scanner hits (not trade signals)" })).toBeInTheDocument();
    expect(screen.getByText("ENTRY")).toBeInTheDocument();
    expect(screen.getByText("EXIT")).toBeInTheDocument();
    expect(screen.getByText(/emits entry\/exit events only/)).toBeInTheDocument();
    const label = screen.getByTestId("source-label");
    expect(label).toHaveTextContent("UPLOADED");
    expect(label).toHaveTextContent("data age 60 min");
    expect(screen.getByText(/incomplete bar/)).toBeInTheDocument();
  });
  it("shows the server's structured error", async () => {
    mockFetch({
      "/strategies": [strategy],
      "/instruments": { items: [{ id: 1, symbol: "SYNTH" }], total: 1, limit: 200, offset: 0 },
      "/scans": { __status: 404, body: { code: "no_candles", message: "No 15m candles stored for SYNTH" } },
    });
    const user = userEvent.setup();
    render(<ScannerScreen onOpenChart={() => {}} />);
    await user.selectOptions(await screen.findByLabelText("Symbol"), "SYNTH");
    await user.selectOptions(screen.getByLabelText("Timeframe"), "15m");
    await user.click(screen.getByRole("button", { name: "Run scan" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("No 15m candles stored for SYNTH (no_candles)");
  });
});

describe("chart screen via app", () => {
  it("draws candles, overlays and markers and shows the data-source label and age", async () => {
    mockFetch({
      "/health": health,
      "/instruments": { items: [{ id: 1, symbol: "SYNTH" }], total: 1, limit: 200, offset: 0 },
      "/charts/SYNTH/5m": chartPayload,
    });
    const user = userEvent.setup();
    render(<App />);
    await user.click(screen.getByRole("button", { name: "Chart" }));
    await user.selectOptions(await screen.findByLabelText("Symbol"), "SYNTH");
    await user.click(screen.getByRole("button", { name: "Show chart" }));
    expect(await screen.findByTestId("chart-canvas")).toBeInTheDocument();
    const label = screen.getByTestId("source-label");
    expect(label).toHaveTextContent("UPLOADED");
    expect(label).toHaveTextContent("data age 2 h");
    expect(screen.getByText(/Adjustment status is unknown/)).toBeInTheDocument();
    await waitFor(() => expect(createSeriesMarkers).toHaveBeenCalledTimes(1));
    const markers = createSeriesMarkers.mock.calls[0]?.[1] as { text: string }[];
    expect(markers[0]?.text).toBe("ENTRY BUY");
  });
  it("says so when there are no saved signals, and not when there are", async () => {
    mockFetch({
      "/health": health,
      "/instruments": { items: [{ id: 1, symbol: "SYNTH" }], total: 1, limit: 200, offset: 0 },
      "/charts/SYNTH/5m": { ...chartPayload, markers: [] },
    });
    const user = userEvent.setup();
    render(<App />);
    await user.click(screen.getByRole("button", { name: "Chart" }));
    await user.selectOptions(await screen.findByLabelText("Symbol"), "SYNTH");
    await user.click(screen.getByRole("button", { name: "Show chart" }));
    expect(await screen.findByTestId("no-signals")).toHaveTextContent("Run the Scanner");
  });
  it("hides the no-signals notice when markers exist", async () => {
    mockFetch({
      "/health": health,
      "/instruments": { items: [{ id: 1, symbol: "SYNTH" }], total: 1, limit: 200, offset: 0 },
      "/charts/SYNTH/5m": chartPayload,
    });
    const user = userEvent.setup();
    render(<App />);
    await user.click(screen.getByRole("button", { name: "Chart" }));
    await user.selectOptions(await screen.findByLabelText("Symbol"), "SYNTH");
    await user.click(screen.getByRole("button", { name: "Show chart" }));
    await screen.findByTestId("chart-canvas");
    expect(screen.queryByTestId("no-signals")).not.toBeInTheDocument();
  });
  it("shows an empty prompt and a not-found error", async () => {
    mockFetch({
      "/health": health,
      "/instruments": { items: [{ id: 1, symbol: "SYNTH" }], total: 1, limit: 200, offset: 0 },
      "/charts/": { __status: 404, body: { code: "no_candles", message: "No 1h candles stored for SYNTH" } },
    });
    const user = userEvent.setup();
    render(<App />);
    await user.click(screen.getByRole("button", { name: "Chart" }));
    expect(await screen.findByText(/Pick a symbol and timeframe/)).toBeInTheDocument();
    await user.selectOptions(await screen.findByLabelText("Symbol"), "SYNTH");
    await user.selectOptions(screen.getByLabelText("Timeframe"), "1h");
    await user.click(screen.getByRole("button", { name: "Show chart" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("no_candles");
  });
});

describe("safety: no order controls anywhere", () => {
  it("no screen has an order-placement control or wording", async () => {
    mockFetch({
      "/health": health,
      "/datasets?": { items: [dataset], total: 1, limit: 200, offset: 0 },
      "/strategies": [strategy],
      "/instruments": { items: [{ id: 1, symbol: "SYNTH" }], total: 1, limit: 200, offset: 0 },
    });
    const user = userEvent.setup();
    render(<App />);
    const forbidden = /place order|buy now|sell now|order entry|submit order|modify order|cancel order|execute trade|go live/i;
    for (const tab of ["Data", "Scanner", "Chart"]) {
      await user.click(screen.getByRole("button", { name: tab }));
      await screen.findByRole("heading", { name: tab });
      expect(document.body.textContent ?? "").not.toMatch(forbidden);
      for (const b of screen.getAllByRole("button")) expect(b.textContent ?? "").not.toMatch(forbidden);
    }
    expect(document.body.textContent).toMatch(/order routing DISABLED/);
  });
});
