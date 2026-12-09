import { useEffect, useState } from "react";
import { get } from "../api";
import type { Health } from "../types";

export function Banner() {
  const [health, setHealth] = useState<Health | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    get<Health>("/health")
      .then(setHealth)
      .catch(() => setFailed(true));
  }, []);
  return (
    <header className="banner" role="banner">
      <strong>SpringPad</strong>
      <span className="pill">mode {health?.features.trading_mode ?? "PAPER"}</span>
      <span className="pill">order routing {health?.features.order_routing ?? "DISABLED"}</span>
      {failed && <span className="pill warn">backend unreachable</span>}
    </header>
  );
}
