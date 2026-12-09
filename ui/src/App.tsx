import { useState } from "react";
import { Banner } from "./components/Banner";
import { ChartScreen } from "./components/ChartScreen";
import { DataScreen } from "./components/DataScreen";
import { ScannerScreen } from "./components/ScannerScreen";

type Tab = "data" | "scanner" | "chart";

export default function App() {
  const [tab, setTab] = useState<Tab>("data");
  const [chartTarget, setChartTarget] = useState<{ symbol: string; timeframe: string } | undefined>();
  return (
    <>
      <Banner />
      <nav aria-label="Screens" className="tabs">
        {(["data", "scanner", "chart"] as const).map((id) => (
          <button key={id} aria-current={tab === id ? "page" : undefined} onClick={() => setTab(id)}>
            {id[0]?.toUpperCase()}
            {id.slice(1)}
          </button>
        ))}
      </nav>
      <main>
        {tab === "data" && <DataScreen />}
        {tab === "scanner" && (
          <ScannerScreen
            onOpenChart={(symbol, timeframe) => {
              setChartTarget({ symbol, timeframe });
              setTab("chart");
            }}
          />
        )}
        {tab === "chart" && <ChartScreen initial={chartTarget} />}
      </main>
      <footer>
        Paper research tool; simulation only. Charts by{" "}
        <a href="https://www.tradingview.com/" target="_blank" rel="noreferrer">
          TradingView Lightweight Charts™
        </a>
        .
      </footer>
    </>
  );
}
