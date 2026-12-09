export interface Health {
  features: { live_orders_enabled: false; order_routing: "DISABLED"; trading_mode: "PAPER" };
  database: { status: string };
  version: string;
}

export interface Dataset {
  id: number;
  symbol: string;
  timeframe: string;
  data_source_label: string;
  file_name: string | null;
  timezone: string;
  adjustment_status: string;
  rows_total: number;
  rows_accepted: number;
  rows_quarantined: number;
  rows_duplicate_existing: number;
  first_ts: number | null;
  last_ts: number | null;
  missing_bars: number;
  has_quarantine_report: boolean;
  created_at: number;
}

export interface RejectedRow {
  row_number: number;
  reason: string;
  message: string;
}

export interface ImportResult {
  dataset: Dataset;
  rejected_preview: RejectedRow[];
  rejected_total: number;
  warnings: string[];
}

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface Instrument {
  id: number;
  symbol: string;
}

export interface Strategy {
  strategy_id: string;
  version: string;
  title: string;
  description: string;
  source: string;
  source_notes: string[];
  signal_types: string[];
  supported_timeframes: string[];
  default_parameters: Record<string, number | boolean>;
  app_design_extensions: string[];
  min_bars_default: number;
}

export interface Signal {
  id: number;
  strategy_id: string;
  strategy_version: string;
  symbol: string;
  timeframe: string;
  signal_type: "ENTRY" | "EXIT" | "SCANNER_HIT" | "LEVEL";
  side: "BUY" | "SELL" | "NONE";
  bar_open_ts: number;
  reference_price: number;
  indicator_values: Record<string, number | null>;
}

export interface ScanResult {
  scan: { id: number; status: string; bars_evaluated: number; events_found: number; new_signals: number };
  symbol: string;
  signals: Signal[];
  warnings: string[];
  data_source: string;
  last_bar_ts: number | null;
  data_age_seconds: number | null;
}

export interface LinePoint {
  time: number;
  value: number;
}

export interface Chart {
  symbol: string;
  timeframe: string;
  data_source: string;
  last_bar_ts: number;
  data_age_seconds: number;
  adjustment_statuses: string[];
  warnings: string[];
  candles: { time: number; open: number; high: number; low: number; close: number; volume: number }[];
  overlays: { ema_fast: LinePoint[]; ema_slow: LinePoint[]; ema_trend: LinePoint[] };
  markers: { time: number; signal_type: string; side: string; price: number; label: string }[];
  parameters: Record<string, number | boolean>;
}

export interface ApiErrorBody {
  code: string;
  message: string;
  details?: unknown;
  correlation_id?: string;
}
