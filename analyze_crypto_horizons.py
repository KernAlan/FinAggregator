"""Reproduce the historical BTC/ETH horizon statistics used in the 2026-08-10 outlook.

The study deliberately samples one observation per month. Daily overlapping samples
would make the effective sample size look much larger than it is, especially at the
24-60 month horizons.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf


AS_OF_EXCLUSIVE = "2026-08-11"
HORIZONS = {"3m": 91, "6m": 182, "12m": 365, "24m": 730, "36m": 1095, "60m": 1825}
TICKERS = {"BTC": "BTC-USD", "ETH": "ETH-USD"}
OUTPUT = Path("data/crypto_horizon_backtest_2026-08-10.json")


def summarize(values: list[float]) -> dict[str, float | int | None]:
    arr = np.asarray(values, dtype=float)
    if not len(arr):
        return {"n": 0, "up_probability": None, "median_return": None, "p10_return": None, "p90_return": None}
    return {
        "n": int(len(arr)),
        "up_probability": float(np.mean(arr > 0)),
        "median_return": float(np.median(arr)),
        "p10_return": float(np.quantile(arr, 0.10)),
        "p90_return": float(np.quantile(arr, 0.90)),
    }


def analyze(ticker: str) -> dict:
    raw = yf.download(
        ticker,
        start="2014-01-01",
        end=AS_OF_EXCLUSIVE,
        auto_adjust=True,
        progress=False,
    )
    close = raw["Close"]
    if isinstance(close, pd.DataFrame):
        close = close.iloc[:, 0]
    frame = pd.DataFrame({"price": close})
    frame["ma200"] = close.rolling(200).mean()
    frame["return_1y"] = close.pct_change(365)
    frame["drawdown_1y"] = close / close.rolling(365).max() - 1
    monthly = frame.resample("ME").last().dropna()

    result = {
        "first_date": str(close.index.min().date()),
        "last_date": str(close.index.max().date()),
        "current": {k: float(v) for k, v in monthly.iloc[-1].items()},
        "monthly_observations": int(len(monthly)),
        "horizons": {},
    }

    for label, days in HORIZONS.items():
        all_returns: list[float] = []
        stressed_returns: list[float] = []
        for date, row in monthly.iterrows():
            future_index = close.index.searchsorted(date + pd.Timedelta(days=days))
            if future_index >= len(close):
                continue
            value = float(close.iloc[future_index] / row["price"] - 1)
            all_returns.append(value)
            if row["price"] < row["ma200"] and row["return_1y"] <= -0.30 and row["drawdown_1y"] <= -0.30:
                stressed_returns.append(value)
        result["horizons"][label] = {
            "all_month_end_starts": summarize(all_returns),
            "stressed_regime": summarize(stressed_returns),
        }
    return result


def main() -> None:
    payload = {
        "as_of": "2026-08-10",
        "methodology": {
            "sampling": "month-end observations",
            "stressed_regime": "price below 200-day MA, trailing 365-day return <= -30%, and 365-day drawdown <= -30%",
            "warning": "Overlapping long-horizon returns, few independent cycles, survivorship, and structural change make these descriptive base rates—not calibrated forecasts.",
        },
        "assets": {asset: analyze(ticker) for asset, ticker in TICKERS.items()},
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote {OUTPUT}")


if __name__ == "__main__":
    main()
