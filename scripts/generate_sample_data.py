"""Generate the committed SYNTHETIC demo CSV (deterministic; not real market data).

python scripts/generate_sample_data.py
"""

from __future__ import annotations

import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.calendar import IST, TradingCalendar
from app.domain.types import Timeframe

OUT = Path(__file__).resolve().parents[1] / "sample_data" / "SYNTHETIC_DEMO_5m.csv"
TICK = 0.05


def tick(x: float) -> float:
    return round(round(x / TICK) * TICK, 2)


def build_rows(start: date = date(2026, 1, 5), days: int = 12, seed: int = 20260105) -> list[str]:
    rng = random.Random(seed)  # noqa: S311 - deterministic synthetic data, not security
    cal = TradingCalendar()  # weekends only; sample range avoids known holidays
    trading_days = cal.trading_days(start, start + timedelta(days=days * 2))[:days]
    price = 1000.0
    drift = 0.0
    rows = ["timestamp,open,high,low,close,volume"]
    for i, ts in enumerate(cal.expected_bar_opens(Timeframe.M5, trading_days[0], trading_days[-1])):
        if i % 90 == 0:  # regime change every ~1.2 sessions so EMAs actually cross
            drift = rng.choice([-1, 1]) * rng.uniform(0.02, 0.07) / 100
        o = tick(price)
        close = price * (1 + drift + rng.gauss(0, 0.0012))
        c = tick(close)
        hi = tick(max(o, c) * (1 + abs(rng.gauss(0, 0.0006))))
        lo = tick(min(o, c) * (1 - abs(rng.gauss(0, 0.0006))))
        hi, lo = max(hi, o, c), min(lo, o, c)
        vol = int(abs(rng.gauss(50000, 15000))) + 1000
        stamp = datetime.fromtimestamp(ts, tz=IST).isoformat(timespec="seconds")
        rows.append(f"{stamp},{o:.2f},{hi:.2f},{lo:.2f},{c:.2f},{vol}")
        price = c
    return rows


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(build_rows()) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
