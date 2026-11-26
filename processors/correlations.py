import logging

import numpy as np
import pandas as pd

from config.assets import CORRELATION_PAIRS

logger = logging.getLogger("finance_agent")


def track_correlation_changes(
    assets_data: dict[str, pd.DataFrame],
    lookback_periods: dict[str, int] | None = None,
) -> list[dict]:
    """Track changes in correlations between key asset pairs."""
    if lookback_periods is None:
        lookback_periods = {"short": 30, "long": 90}

    changes: list[dict] = []
    max_lookback = max(lookback_periods.values())

    for ticker1, ticker2 in CORRELATION_PAIRS:
        if ticker1 not in assets_data or ticker2 not in assets_data:
            continue

        data1 = assets_data[ticker1]
        data2 = assets_data[ticker2]

        if len(data1) < max_lookback or len(data2) < max_lookback:
            continue

        returns1 = data1["Close"].pct_change().dropna()
        returns2 = data2["Close"].pct_change().dropna()
        common = returns1.index.intersection(returns2.index)

        if len(common) < max_lookback:
            continue

        r1 = returns1.loc[common]
        r2 = returns2.loc[common]

        correlations: dict[str, float] = {}
        for period_name, days in lookback_periods.items():
            if len(common) < days or days < 2:
                continue
            p1 = r1[-days:].values
            p2 = r2[-days:].values
            if len(p1) < 2 or len(p2) < 2:
                continue
            try:
                corr = np.corrcoef(p1, p2)[0, 1]
                if not np.isnan(corr):
                    correlations[period_name] = round(corr, 2)
            except Exception as exc:
                logger.warning("Correlation error %s vs %s (%s): %s", ticker1, ticker2, period_name, exc)

        if "short" not in correlations or "long" not in correlations:
            continue

        change = correlations["short"] - correlations["long"]
        pair_data: dict = {
            "pair": f"{ticker1} vs {ticker2}",
            "short_term_corr": correlations["short"],
            "long_term_corr": correlations["long"],
            "correlation_change": round(change, 2),
        }

        if abs(change) >= 0.2:
            pair_data["interpretation"] = (
                "Strengthening relationship" if change > 0
                else "Weakening relationship"
            )
        else:
            pair_data["interpretation"] = "Stable relationship"

        changes.append(pair_data)

    changes.sort(key=lambda x: abs(x["correlation_change"]), reverse=True)
    return changes


def calculate_correlations(
    assets_data: dict[str, pd.DataFrame],
) -> tuple[pd.DataFrame, list[dict]]:
    """Calculate full correlation matrix and key-pair change tracking."""
    tickers = list(assets_data.keys())
    corr_matrix = pd.DataFrame(index=tickers, columns=tickers)

    returns_data: dict[str, pd.Series] = {}
    for ticker, data in assets_data.items():
        if not data.empty and len(data) > 30:
            returns_data[ticker] = data["Close"].pct_change().dropna()

    for ticker1 in tickers:
        if ticker1 not in returns_data:
            continue
        for ticker2 in tickers:
            if ticker2 not in returns_data:
                continue
            ret1 = returns_data[ticker1]
            ret2 = returns_data[ticker2]
            common = ret1.index.intersection(ret2.index)
            if len(common) <= 10:
                corr_matrix.loc[ticker1, ticker2] = 0.0
                continue
            try:
                a1 = ret1.loc[common].values
                a2 = ret2.loc[common].values
                mask = ~(np.isnan(a1) | np.isnan(a2))
                f1, f2 = a1[mask], a2[mask]
                if len(f1) > 10:
                    corr = np.corrcoef(f1, f2)[0, 1]
                    corr_matrix.loc[ticker1, ticker2] = round(corr, 2) if np.isfinite(corr) else 0.0
                else:
                    corr_matrix.loc[ticker1, ticker2] = 0.0
            except Exception as exc:
                logger.warning("Correlation error %s/%s: %s", ticker1, ticker2, exc)
                corr_matrix.loc[ticker1, ticker2] = 0.0

    correlation_changes = track_correlation_changes(assets_data)
    return corr_matrix, correlation_changes
