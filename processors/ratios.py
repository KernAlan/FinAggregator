import logging

import pandas as pd

from utils.serialization import to_python

logger = logging.getLogger("finance_agent")

# Minimal mode ratios (all tickers available in MINIMAL_ASSETS + overlap)
MINIMAL_RATIOS = [
    {"num": "IWM", "den": "SPY", "label": "IWM/SPY", "signal": "Small cap vs large cap breadth"},
    {"num": "QQQ", "den": "SPY", "label": "QQQ/SPY", "signal": "Growth tilt vs broad market"},
    {"num": "HYG", "den": "BND", "label": "HYG/BND", "signal": "Credit risk appetite"},
    {"num": "GLD", "den": "SPY", "label": "GLD/SPY", "signal": "Safe haven demand"},
]

# Full mode additional ratios
FULL_RATIOS = [
    {"num": "XLY", "den": "XLP", "label": "XLY/XLP", "signal": "Cyclical vs defensive consumer"},
    {"num": "CPER", "den": "GLD", "label": "CPER/GLD", "signal": "Copper/gold = growth expectations"},
    {"num": "EEM", "den": "SPY", "label": "EEM/SPY", "signal": "Emerging vs US equity"},
    {"num": "USO", "den": "GLD", "label": "USO/GLD", "signal": "Energy vs safe haven"},
]


def _compute_ratio(num_data: pd.DataFrame, den_data: pd.DataFrame) -> pd.Series | None:
    """Compute price ratio series aligned by date."""
    try:
        num_close = num_data["Close"].rename("num")
        den_close = den_data["Close"].rename("den")
        merged = pd.concat([num_close, den_close], axis=1).dropna()
        if len(merged) < 50:
            return None
        return merged["num"] / merged["den"]
    except Exception:
        return None


def _analyze_ratio(ratio_series: pd.Series, label: str, signal: str) -> dict | None:
    """Analyze a single ratio series and return summary dict."""
    if ratio_series is None or len(ratio_series) < 50:
        return None

    current = to_python(ratio_series.iloc[-1])
    ma50 = to_python(ratio_series.rolling(50).mean().iloc[-1])

    ma200 = None
    trend_vs_200 = None
    if len(ratio_series) >= 200:
        ma200 = to_python(ratio_series.rolling(200).mean().iloc[-1])
        trend_vs_200 = "above" if current > ma200 else "below"

    # 20-day change %
    change_20d = None
    if len(ratio_series) >= 20:
        prev = to_python(ratio_series.iloc[-20])
        if prev != 0:
            change_20d = round((current / prev - 1) * 100, 2)

    # Detect 200-day MA cross in last 5 days
    crossed_200ma = None
    if ma200 is not None and len(ratio_series) >= 205:
        ma200_series = ratio_series.rolling(200).mean()
        recent = ratio_series.iloc[-5:]
        recent_ma = ma200_series.iloc[-5:]
        above_now = current > ma200
        # Check if 5 days ago it was on the other side
        if len(recent) >= 5 and len(recent_ma) >= 5:
            was_above = to_python(recent.iloc[0]) > to_python(recent_ma.iloc[0])
            if above_now and not was_above:
                crossed_200ma = "bullish_cross"
            elif not above_now and was_above:
                crossed_200ma = "bearish_cross"

    result = {
        "label": label,
        "signal": signal,
        "current_ratio": round(current, 4),
        "ma_50": round(ma50, 4) if ma50 is not None else None,
        "ma_200": round(ma200, 4) if ma200 is not None else None,
        "trend_vs_200dma": trend_vs_200,
        "change_20d_pct": change_20d,
    }

    if crossed_200ma:
        result["crossed_200ma"] = crossed_200ma

    return result


def calculate_intermarket_ratios(
    assets_data: dict[str, pd.DataFrame],
    minimal_mode: bool = True,
) -> tuple[list[dict], list[str]]:
    """Calculate intermarket ratios from existing price data.

    Returns a list of ratio analysis dicts.
    """
    ratio_defs = list(MINIMAL_RATIOS)
    if not minimal_mode:
        ratio_defs.extend(FULL_RATIOS)

    results = []
    insights = []

    for rdef in ratio_defs:
        num_data = assets_data.get(rdef["num"])
        den_data = assets_data.get(rdef["den"])
        if num_data is None or den_data is None:
            continue
        if num_data.empty or den_data.empty:
            continue

        ratio_series = _compute_ratio(num_data, den_data)
        if ratio_series is None:
            continue

        analysis = _analyze_ratio(ratio_series, rdef["label"], rdef["signal"])
        if analysis:
            results.append(analysis)
            # Generate insight for significant trend breaks
            crossed = analysis.get("crossed_200ma")
            if crossed:
                direction = "crossed above" if crossed == "bullish_cross" else "crossed below"
                insights.append(
                    f"Ratio Alert: {analysis['label']} {direction} 200-day MA "
                    f"(current: {analysis['current_ratio']:.4f}) — {analysis['signal']}"
                )

    return results, insights
