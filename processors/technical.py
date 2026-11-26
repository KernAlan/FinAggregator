import logging
import math
from datetime import datetime

import numpy as np
import pandas as pd

from utils.serialization import to_python

logger = logging.getLogger("finance_agent")

_TRADING_DAYS_PER_YEAR = 252


def calculate_rsi(close_series: pd.Series, period: int = 14) -> float | None:
    """Calculate RSI using Wilder's exponential smoothing."""
    delta = close_series.diff()
    gains = delta.where(delta > 0, 0.0)
    losses = (-delta).where(delta < 0, 0.0)
    # Wilder's smoothing: EMA with alpha = 1/period
    avg_gain = to_python(
        gains.ewm(alpha=1 / period, min_periods=period, adjust=False).mean().iloc[-1]
    )
    avg_loss = to_python(
        losses.ewm(alpha=1 / period, min_periods=period, adjust=False).mean().iloc[-1]
    )
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return round(100 - (100 / (1 + rs)), 2)


def calculate_macd(close_series: pd.Series) -> dict | None:
    """Calculate MACD line, signal line, and histogram."""
    exp12 = close_series.ewm(span=12, adjust=False).mean()
    exp26 = close_series.ewm(span=26, adjust=False).mean()
    macd_line = exp12 - exp26
    signal_line = macd_line.ewm(span=9, adjust=False).mean()
    histogram = macd_line - signal_line
    return {
        "MACD_line": round(to_python(macd_line.iloc[-1]), 2),
        "MACD_signal": round(to_python(signal_line.iloc[-1]), 2),
        "MACD_histogram": round(to_python(histogram.iloc[-1]), 2),
    }


def determine_trend(close_series: pd.Series) -> str:
    """Determine trend from 20/50 day moving average crossover."""
    short_ma = close_series.rolling(window=20).mean()
    long_ma = close_series.rolling(window=50).mean()

    short_current = to_python(short_ma.iloc[-1])
    short_prev = to_python(short_ma.iloc[-2])
    long_current = to_python(long_ma.iloc[-1])
    long_prev = to_python(long_ma.iloc[-2])

    trend_window = min(20, len(close_series) - 1)
    short_past = to_python(short_ma.iloc[-trend_window])
    long_past = to_python(long_ma.iloc[-trend_window])

    if short_current > long_current and short_past < long_past:
        return "Recent Bullish Crossover"
    if short_current < long_current and short_past > long_past:
        return "Recent Bearish Crossover"
    if short_current > long_current and short_prev > long_prev:
        return "Uptrend"
    if short_current < long_current and short_prev < long_prev:
        return "Downtrend"
    return "Consolidation/Mixed"


def create_market_summary(
    data: pd.DataFrame,
    name: str,
    ticker: str,
    lookback_periods: dict[str, int],
) -> dict | None:
    """Create an aggregated market summary for a single asset."""
    if data.empty:
        return None

    latest_date = data.index[-1].strftime("%Y-%m-%d")
    current_price = to_python(data["Close"].iloc[-1])

    returns: dict[str, float | None] = {}
    volatility: dict[str, float | None] = {}
    latest_ts = data.index[-1]

    for period_name, calendar_days in lookback_periods.items():
        # Use date-based lookback so calendar days map correctly
        # regardless of whether data is trading-day or calendar-day indexed.
        target_date = latest_ts - pd.Timedelta(days=calendar_days)
        mask = data.index <= target_date
        if not mask.any():
            continue
        prior_price = to_python(data["Close"].loc[mask].iloc[-1])
        period_return = (current_price / prior_price - 1) * 100
        returns[period_name] = round(period_return, 2)

        if calendar_days > 5:
            vol_data = data.loc[data.index > target_date, "Close"]
            daily_rets = vol_data.pct_change().dropna()
            if len(daily_rets) >= 5:
                ann_vol = to_python(daily_rets.std()) * math.sqrt(_TRADING_DAYS_PER_YEAR) * 100
                volatility[period_name] = round(ann_vol, 2)

    tech: dict[str, float | dict] = {}

    if len(data) >= 50:
        ma50 = to_python(data["Close"].rolling(window=50).mean().iloc[-1])
        tech["MA_50"] = round(ma50, 2)
        tech["Price_to_MA50"] = round(current_price / ma50, 2)

    if len(data) >= 200:
        ma200 = to_python(data["Close"].rolling(window=200).mean().iloc[-1])
        tech["MA_200"] = round(ma200, 2)
        tech["Price_to_MA200"] = round(current_price / ma200, 2)

    if len(data) >= 14:
        try:
            rsi = calculate_rsi(data["Close"])
            if rsi is not None:
                tech["RSI_14"] = rsi
        except Exception as exc:
            logger.warning("RSI error for %s: %s", ticker, exc)

    if len(data) >= 26:
        try:
            macd = calculate_macd(data["Close"])
            if macd is not None:
                tech.update(macd)
        except Exception as exc:
            logger.warning("MACD error for %s: %s", ticker, exc)

    # Bollinger Bands (20-period, 2 standard deviations)
    if len(data) >= 20:
        try:
            bb_ma = to_python(data["Close"].rolling(window=20).mean().iloc[-1])
            bb_std = to_python(data["Close"].rolling(window=20).std().iloc[-1])
            if bb_std > 0:
                tech["BB_upper"] = round(bb_ma + 2 * bb_std, 2)
                tech["BB_middle"] = round(bb_ma, 2)
                tech["BB_lower"] = round(bb_ma - 2 * bb_std, 2)
                bb_width = (4 * bb_std / bb_ma) * 100
                tech["BB_width_pct"] = round(bb_width, 2)
                bb_pos = (current_price - (bb_ma - 2 * bb_std)) / (4 * bb_std)
                tech["BB_position"] = round(bb_pos, 2)  # 0=lower band, 0.5=middle, 1=upper
        except Exception as exc:
            logger.warning("Bollinger error for %s: %s", ticker, exc)

    # ATR (14-period Average True Range)
    if len(data) >= 14 and "High" in data.columns and "Low" in data.columns:
        try:
            high = data["High"]
            low = data["Low"]
            prev_close = data["Close"].shift(1)
            tr = pd.concat([
                high - low,
                (high - prev_close).abs(),
                (low - prev_close).abs(),
            ], axis=1).max(axis=1)
            atr_val = to_python(tr.rolling(window=14).mean().iloc[-1])
            tech["ATR_14"] = round(atr_val, 2)
            tech["ATR_pct"] = round(atr_val / current_price * 100, 2)
        except Exception as exc:
            logger.warning("ATR error for %s: %s", ticker, exc)

    # Volume analysis
    if len(data) >= 20 and "Volume" in data.columns:
        try:
            vol_20 = data["Volume"].iloc[-20:]
            avg_vol = to_python(vol_20.mean())
            recent_vol = to_python(data["Volume"].iloc[-5:].mean())
            if avg_vol > 0:
                tech["volume_ratio"] = round(recent_vol / avg_vol, 2)
                tech["volume_trend"] = "Above Average" if recent_vol > avg_vol else "Below Average"

            # OBV divergence (20-day)
            close_diff = data["Close"].diff()
            obv = (data["Volume"] * np.sign(close_diff)).fillna(0).cumsum()
            price_up = to_python(data["Close"].iloc[-1]) > to_python(data["Close"].iloc[-20])
            obv_up = to_python(obv.iloc[-1]) > to_python(obv.iloc[-20])
            if price_up and not obv_up:
                tech["volume_divergence"] = "Bearish"
            elif not price_up and obv_up:
                tech["volume_divergence"] = "Bullish"
            else:
                tech["volume_divergence"] = "Confirming"
        except Exception as exc:
            logger.warning("Volume error for %s: %s", ticker, exc)

    # Risk metrics: drawdown and Sharpe ratio
    risk_metrics: dict[str, float | None] = {}
    close = data["Close"]
    if len(close) >= _TRADING_DAYS_PER_YEAR:
        try:
            trailing = close.iloc[-_TRADING_DAYS_PER_YEAR:]
            rolling_max = trailing.cummax()
            drawdowns = (trailing / rolling_max - 1) * 100
            risk_metrics["max_drawdown_1y_pct"] = round(to_python(drawdowns.min()), 2)
            risk_metrics["current_drawdown_pct"] = round(to_python(drawdowns.iloc[-1]), 2)
        except Exception as exc:
            logger.warning("Drawdown error for %s: %s", ticker, exc)

        yearly_return = returns.get("yearly")
        yearly_vol = volatility.get("yearly")
        if yearly_return is not None and yearly_vol is not None and yearly_vol != 0:
            risk_metrics["sharpe_ratio"] = round(yearly_return / yearly_vol, 2)
        else:
            risk_metrics["sharpe_ratio"] = None
    else:
        risk_metrics["max_drawdown_1y_pct"] = None
        risk_metrics["current_drawdown_pct"] = None
        risk_metrics["sharpe_ratio"] = None

    summary: dict = {
        "name": name,
        "ticker": ticker,
        "date": latest_date,
        "current_price": round(current_price, 2),
        "returns": {
            "daily": returns.get("daily"),
            "weekly": returns.get("weekly"),
            "monthly": returns.get("monthly"),
            "quarterly": returns.get("quarterly"),
            "yearly": returns.get("yearly"),
        },
        "volatility_annualized": {
            "weekly": volatility.get("weekly"),
            "monthly": volatility.get("monthly"),
            "quarterly": volatility.get("quarterly"),
            "yearly": volatility.get("yearly"),
        },
        "risk_metrics": risk_metrics,
        "technical_indicators": tech,
    }

    if len(data) >= 90:
        try:
            summary["trend"] = determine_trend(data["Close"])
        except Exception as exc:
            logger.warning("Trend error for %s: %s", ticker, exc)
            summary["trend"] = "Calculation Error"

    return summary


def summarize_macro_indicator(
    data: pd.Series,
    name: str,
    series_id: str,
    frequency: str = "unknown",
) -> dict | None:
    """Create a summary of a macroeconomic FRED series.

    Includes ``frequency`` and ``days_since_update`` so the consuming AI
    can judge how fresh the data is.
    """
    if data.empty:
        return None

    data = data.sort_index()
    latest_date = data.index[-1].strftime("%Y-%m-%d")
    current_value = to_python(data.iloc[-1])

    days_since = (datetime.today() - pd.Timestamp(data.index[-1]).to_pydatetime()).days

    changes: dict = {}
    if len(data) > 1:
        previous = to_python(data.iloc[-2])
        changes["previous_period"] = round(current_value - previous, 2)
        changes["previous_period_pct"] = round((current_value / previous - 1) * 100, 2) if previous != 0 else None

    yearly_data = data[data.index < (data.index[-1] - pd.DateOffset(months=11))]
    if not yearly_data.empty:
        year_ago = to_python(yearly_data.iloc[-1])
        changes["year_over_year"] = round(current_value - year_ago, 2)
        changes["year_over_year_pct"] = round((current_value / year_ago - 1) * 100, 2) if year_ago != 0 else None

    if len(data) >= 3:
        recent = data.iloc[-3:].values
        if all(recent[i] < recent[i + 1] for i in range(len(recent) - 1)):
            trend = "Increasing"
        elif all(recent[i] > recent[i + 1] for i in range(len(recent) - 1)):
            trend = "Decreasing"
        else:
            trend = "Mixed/Stable"
    else:
        trend = "Insufficient Data"

    summary: dict = {
        "name": name,
        "series_id": series_id,
        "frequency": frequency,
        "date": latest_date,
        "days_since_update": days_since,
        "current_value": round(current_value, 2) if not pd.isna(current_value) else None,
        "changes": changes,
        "trend": trend,
    }

    if len(data) > 12:
        hi = to_python(data.max())
        lo = to_python(data.min())
        summary["five_year_high"] = round(hi, 2)
        summary["five_year_low"] = round(lo, 2)
        summary["current_vs_high_pct"] = round((current_value / hi - 1) * 100, 2) if hi != 0 else None

    return summary
