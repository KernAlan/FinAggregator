import datetime
import logging
from typing import Any

import numpy as np
import pandas as pd

from utils.serialization import to_python

logger = logging.getLogger("finance_agent")


def _data_quality_for_series(df: pd.DataFrame) -> dict[str, Any]:
    if df is None or df.empty:
        return {
            "rows": 0,
            "start": None,
            "end": None,
            "duplicate_timestamps": 0,
            "null_close_rows": 0,
            "non_positive_close_rows": 0,
            "largest_gap_days": None,
        }

    dupes = int(df.index.duplicated().sum())
    null_close = int(df["Close"].isna().sum()) if "Close" in df.columns else len(df)
    non_positive = int((pd.to_numeric(df["Close"], errors="coerce") <= 0).sum()) if "Close" in df.columns else len(df)

    diffs = df.index.to_series().sort_values().diff().dropna()
    largest_gap = None
    if len(diffs) > 0:
        largest_gap = round(float(diffs.max().total_seconds() / 86400), 2)

    return {
        "rows": int(len(df)),
        "start": df.index.min().strftime("%Y-%m-%d"),
        "end": df.index.max().strftime("%Y-%m-%d"),
        "duplicate_timestamps": dupes,
        "null_close_rows": null_close,
        "non_positive_close_rows": non_positive,
        "largest_gap_days": largest_gap,
    }


def _rolling_factor_metrics(asset_close: pd.Series, benchmark_close: pd.Series, window: int = 60) -> dict[str, Any]:
    out = {
        "beta_60d": None,
        "corr_60d": None,
        "downside_beta_60d": None,
        "up_capture_60d": None,
        "down_capture_60d": None,
    }

    merged = pd.concat([asset_close.rename("asset"), benchmark_close.rename("bm")], axis=1).dropna()
    if len(merged) < window + 2:
        return out

    rets = merged.pct_change().dropna()
    recent = rets.iloc[-window:]
    if len(recent) < 20:
        return out

    var_bm = to_python(recent["bm"].var())
    if var_bm and var_bm > 0:
        cov = to_python(recent["asset"].cov(recent["bm"]))
        out["beta_60d"] = round(cov / var_bm, 4)

    corr = to_python(recent["asset"].corr(recent["bm"]))
    if corr is not None and np.isfinite(corr):
        out["corr_60d"] = round(corr, 4)

    down = recent[recent["bm"] < 0]
    if len(down) > 5:
        var_down = to_python(down["bm"].var())
        if var_down and var_down > 0:
            out["downside_beta_60d"] = round(to_python(down["asset"].cov(down["bm"])) / var_down, 4)
        bm_down = to_python(down["bm"].mean())
        if bm_down and bm_down != 0:
            out["down_capture_60d"] = round(to_python(down["asset"].mean()) / bm_down, 4)

    up = recent[recent["bm"] > 0]
    if len(up) > 5:
        bm_up = to_python(up["bm"].mean())
        if bm_up and bm_up != 0:
            out["up_capture_60d"] = round(to_python(up["asset"].mean()) / bm_up, 4)

    return out


def _asset_feature_snapshot(df: pd.DataFrame, benchmark: pd.DataFrame | None = None) -> dict[str, Any]:
    close = pd.to_numeric(df["Close"], errors="coerce").dropna()
    if len(close) < 30:
        return {}

    daily_rets = close.pct_change().dropna()
    trailing_60 = daily_rets.iloc[-60:] if len(daily_rets) >= 60 else daily_rets
    trailing_252 = daily_rets.iloc[-252:] if len(daily_rets) >= 252 else daily_rets

    features: dict[str, Any] = {
        "last_close": round(to_python(close.iloc[-1]), 4),
        "ret_1d_pct": round(to_python((close.iloc[-1] / close.iloc[-2] - 1) * 100), 4) if len(close) >= 2 else None,
        "ret_5d_pct": round(to_python((close.iloc[-1] / close.iloc[-6] - 1) * 100), 4) if len(close) >= 6 else None,
        "ret_20d_pct": round(to_python((close.iloc[-1] / close.iloc[-21] - 1) * 100), 4) if len(close) >= 21 else None,
        "ret_60d_pct": round(to_python((close.iloc[-1] / close.iloc[-61] - 1) * 100), 4) if len(close) >= 61 else None,
        "ret_252d_pct": round(to_python((close.iloc[-1] / close.iloc[-253] - 1) * 100), 4) if len(close) >= 253 else None,
        "vol_20d_annualized_pct": (
            round(to_python(daily_rets.iloc[-20:].std()) * np.sqrt(252) * 100, 4) if len(daily_rets) >= 20 else None
        ),
        "vol_60d_annualized_pct": (
            round(to_python(trailing_60.std()) * np.sqrt(252) * 100, 4) if len(trailing_60) >= 20 else None
        ),
        "sharpe_like_252d": (
            round((to_python(trailing_252.mean()) * 252) / (to_python(trailing_252.std()) * np.sqrt(252)), 4)
            if len(trailing_252) >= 60 and to_python(trailing_252.std()) not in (0, None)
            else None
        ),
        "skew_60d": round(to_python(trailing_60.skew()), 4) if len(trailing_60) >= 20 else None,
        "kurtosis_60d": round(to_python(trailing_60.kurt()), 4) if len(trailing_60) >= 20 else None,
        "autocorr1_60d": round(to_python(trailing_60.autocorr(lag=1)), 4) if len(trailing_60) >= 20 else None,
        "price_to_ma50": (
            round(to_python(close.iloc[-1] / close.rolling(50).mean().iloc[-1]), 4) if len(close) >= 50 else None
        ),
        "price_to_ma200": (
            round(to_python(close.iloc[-1] / close.rolling(200).mean().iloc[-1]), 4) if len(close) >= 200 else None
        ),
    }

    if benchmark is not None and not benchmark.empty and "Close" in benchmark.columns:
        features.update(_rolling_factor_metrics(close, benchmark["Close"]))

    return features


def _build_price_history_payload(assets_data: dict[str, pd.DataFrame]) -> dict[str, list[dict]]:
    payload: dict[str, list[dict]] = {}
    for ticker, df in assets_data.items():
        if df is None or df.empty:
            payload[ticker] = []
            continue
        out_df = df.copy().sort_index()
        out_df = out_df.reset_index().rename(columns={"index": "timestamp", "date": "timestamp"})
        out_df["timestamp"] = pd.to_datetime(out_df["timestamp"]).dt.strftime("%Y-%m-%d")
        keep_cols = [c for c in ["timestamp", "Open", "High", "Low", "Close", "Volume"] if c in out_df.columns]
        payload[ticker] = out_df[keep_cols].to_dict(orient="records")
    return payload


def _build_return_panel(assets_data: dict[str, pd.DataFrame]) -> list[dict]:
    series_map = {}
    for ticker, df in assets_data.items():
        if df is None or df.empty or "Close" not in df.columns:
            continue
        series_map[ticker] = pd.to_numeric(df["Close"], errors="coerce").pct_change()

    if not series_map:
        return []

    panel = pd.DataFrame(series_map).sort_index()
    panel = panel.dropna(how="all")
    panel = panel.tail(252)
    panel = panel.reset_index().rename(columns={"index": "timestamp", "date": "timestamp"})
    panel["timestamp"] = pd.to_datetime(panel["timestamp"]).dt.strftime("%Y-%m-%d")
    return panel.to_dict(orient="records")


def _market_regime_snapshot(
    assets_data: dict[str, pd.DataFrame], macro_summaries: list[dict]
) -> dict[str, Any]:
    out: dict[str, Any] = {}

    spy = assets_data.get("SPY")
    if spy is not None and not spy.empty and "Close" in spy.columns:
        close = pd.to_numeric(spy["Close"], errors="coerce").dropna()
        if len(close) >= 200:
            ma200 = to_python(close.rolling(200).mean().iloc[-1])
            last = to_python(close.iloc[-1])
            out["equity_trend"] = "risk_on" if last > ma200 else "risk_off"
            out["spy_vs_200dma"] = round(last / ma200, 4) if ma200 else None

    macro = {m.get("name"): m for m in macro_summaries}
    vix = macro.get("VIX", {}).get("current_value")
    spread = macro.get("Corporate Bond Spread", {}).get("current_value")
    yc = macro.get("Treasury Yield Curve", {}).get("current_value")
    if vix is not None:
        out["vix"] = round(to_python(vix), 2)
    if spread is not None:
        out["credit_spread"] = round(to_python(spread), 2)
    if yc is not None:
        out["yield_curve_10y_2y"] = round(to_python(yc), 2)

    return out


def build_quant_research_dataset(
    *,
    assets_map: dict[str, str],
    assets_data: dict[str, pd.DataFrame],
    macro_summaries: list[dict],
    macro_histories: dict[str, dict] | None = None,
    yfinance_quant_data: dict[str, Any] | None = None,
    include_price_history: bool = True,
    include_macro_history: bool = True,
) -> dict[str, Any]:
    """Build a quant-style large JSON payload with full research context."""
    benchmark = assets_data.get("SPY")

    quality = {ticker: _data_quality_for_series(df) for ticker, df in assets_data.items()}
    features = {}
    for _, ticker in assets_map.items():
        df = assets_data.get(ticker)
        if df is None or df.empty:
            continue
        features[ticker] = _asset_feature_snapshot(df, benchmark=benchmark)

    dataset: dict[str, Any] = {
        "schema_version": "quant-research-v1",
        "generated_at_utc": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "universe": {
            "asset_count": len(assets_map),
            "assets": assets_map,
        },
        "data_quality": {
            "per_asset": quality,
            "assets_with_issues": [
                t
                for t, q in quality.items()
                if q["duplicate_timestamps"] > 0
                or q["null_close_rows"] > 0
                or q["non_positive_close_rows"] > 0
            ],
            "issue_count": int(
                sum(
                    1
                    for _, q in quality.items()
                    if q["duplicate_timestamps"] > 0
                    or q["null_close_rows"] > 0
                    or q["non_positive_close_rows"] > 0
                )
            ),
        },
        "feature_snapshot": features,
        "market_regime": _market_regime_snapshot(assets_data, macro_summaries),
        "returns_panel_1y": _build_return_panel(assets_data),
    }

    if include_price_history:
        dataset["price_history"] = _build_price_history_payload(assets_data)

    if include_macro_history and macro_histories:
        dataset["macro_history"] = macro_histories

    if yfinance_quant_data:
        dataset["yfinance_quant"] = yfinance_quant_data

    return dataset
