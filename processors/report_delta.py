import glob
import json
import logging
import os
import re

logger = logging.getLogger("finance_agent")

_REPORT_PATTERN = re.compile(r"daily_market_report_(\d{4}-\d{2}-\d{2})\.json$")


def _find_previous_report(data_dir: str, current_date: str) -> dict | None:
    """Find and load the most recent previous report."""
    candidates = []
    for path in glob.glob(os.path.join(data_dir, "daily_market_report_*.json")):
        match = _REPORT_PATTERN.search(os.path.basename(path))
        if match:
            date_str = match.group(1)
            if date_str < current_date:
                candidates.append((date_str, path))

    if not candidates:
        return None

    candidates.sort(key=lambda x: x[0], reverse=True)
    prev_date, prev_path = candidates[0]
    try:
        with open(prev_path, "r") as f:
            report = json.load(f)
        report["_prev_date"] = prev_date
        return report
    except Exception as exc:
        logger.warning("Failed to load previous report %s: %s", prev_path, exc)
        return None


def _compare_macro(current_macro: list[dict], prev_macro: list[dict]) -> list[dict]:
    """Compare macro indicators between two reports."""
    prev_by_name = {m["name"]: m for m in prev_macro}
    changes = []

    for curr in current_macro:
        name = curr.get("name")
        if not name:
            continue
        prev = prev_by_name.get(name)
        if not prev:
            continue

        curr_val = curr.get("current_value")
        prev_val = prev.get("current_value")
        if curr_val is None or prev_val is None:
            continue

        abs_change = round(curr_val - prev_val, 4)
        pct_change = round((curr_val / prev_val - 1) * 100, 2) if prev_val != 0 else None

        # Flag significant moves using 5-year high/low range as proxy
        significant = False
        hi = curr.get("five_year_high")
        lo = curr.get("five_year_low")
        if hi is not None and lo is not None and hi != lo:
            range_val = hi - lo
            if range_val > 0 and abs(abs_change) > range_val * 0.1:
                significant = True

        entry = {
            "indicator": name,
            "previous_value": prev_val,
            "current_value": curr_val,
            "absolute_change": abs_change,
            "pct_change": pct_change,
            "significant": significant,
        }

        prev_trend = prev.get("trend")
        curr_trend = curr.get("trend")
        if prev_trend and curr_trend and prev_trend != curr_trend:
            entry["trend_change"] = f"{prev_trend} -> {curr_trend}"

        changes.append(entry)

    return changes


def _compare_market_signals(
    current_market: list[dict], prev_market: list[dict]
) -> list[dict]:
    """Detect trend and breadth signal changes."""
    prev_by_ticker = {m["ticker"]: m for m in prev_market}
    signal_flips = []

    for curr in current_market:
        ticker = curr.get("ticker")
        if not ticker:
            continue
        prev = prev_by_ticker.get(ticker)
        if not prev:
            continue

        curr_trend = curr.get("trend")
        prev_trend = prev.get("trend")
        if curr_trend and prev_trend and curr_trend != prev_trend:
            signal_flips.append({
                "type": "trend_change",
                "ticker": ticker,
                "name": curr.get("name", ticker),
                "previous": prev_trend,
                "current": curr_trend,
            })

    return signal_flips


def _compare_cot(current_cot: list[dict] | None, prev_cot: list[dict] | None) -> list[dict]:
    """Detect COT signal changes."""
    if not current_cot or not prev_cot:
        return []

    prev_by_contract = {c["contract"]: c for c in prev_cot}
    changes = []

    for curr in current_cot:
        contract = curr.get("contract")
        if not contract:
            continue
        prev = prev_by_contract.get(contract)
        if not prev:
            continue

        curr_signal = curr.get("signal")
        prev_signal = prev.get("signal")
        if curr_signal and prev_signal and curr_signal != prev_signal:
            changes.append({
                "type": "cot_signal_change",
                "contract": contract,
                "previous": prev_signal,
                "current": curr_signal,
            })

    return changes


def _compare_sentiment(current: dict | None, prev: dict | None) -> dict | None:
    """Compare crypto Fear & Greed values."""
    if not current or not prev:
        return None

    curr_fng = current.get("fear_greed", {})
    prev_fng = prev.get("fear_greed", {})
    curr_val = curr_fng.get("value")
    prev_val = prev_fng.get("value")

    if curr_val is None or prev_val is None:
        return None

    return {
        "previous_value": prev_val,
        "current_value": curr_val,
        "change": curr_val - prev_val,
        "direction": "up" if curr_val > prev_val else "down" if curr_val < prev_val else "flat",
        "previous_classification": prev_fng.get("classification"),
        "current_classification": curr_fng.get("classification"),
    }


def _detect_new_stale_warnings(
    current_macro: list[dict], prev_macro: list[dict]
) -> list[str]:
    """Find indicators that are stale now but weren't in the previous report."""
    from processors.insights import _STALE_DAYS

    prev_by_name = {m["name"]: m for m in prev_macro}
    new_stale = []

    for curr in current_macro:
        name = curr.get("name")
        days = curr.get("days_since_update")
        freq = curr.get("frequency", "unknown")
        threshold = _STALE_DAYS.get(freq, 90)

        if days is not None and days > threshold:
            prev = prev_by_name.get(name)
            if prev:
                prev_days = prev.get("days_since_update")
                if prev_days is None or prev_days <= threshold:
                    new_stale.append(
                        f"{name}: now {days} days old (threshold: {threshold}d)"
                    )
            else:
                new_stale.append(
                    f"{name}: now {days} days old (threshold: {threshold}d)"
                )

    return new_stale


def compute_report_delta(report: dict, data_dir: str) -> dict | None:
    """Compare current report against the most recent previous report.

    Returns a delta dict, or None if no previous report exists.
    """
    current_date = report.get("report_date", "")
    prev_report = _find_previous_report(data_dir, current_date)
    if prev_report is None:
        logger.info("No previous report found for delta comparison")
        return None

    prev_date = prev_report.get("_prev_date", prev_report.get("report_date", "unknown"))
    logger.info("Computing report delta vs %s", prev_date)

    delta: dict = {
        "previous_report_date": prev_date,
        "current_report_date": current_date,
    }

    # Macro changes
    current_macro = report.get("macro_data", [])
    prev_macro = prev_report.get("macro_data", [])
    macro_changes = _compare_macro(current_macro, prev_macro)
    delta["macro_changes"] = macro_changes
    delta["significant_macro_changes"] = [c for c in macro_changes if c.get("significant")]

    # Market signal flips
    current_market = report.get("market_data", [])
    prev_market = prev_report.get("market_data", [])
    delta["market_signal_changes"] = _compare_market_signals(current_market, prev_market)

    # Breadth comparison
    curr_breadth = report.get("breadth", {})
    prev_breadth = prev_report.get("breadth", {})
    if curr_breadth and prev_breadth:
        curr_200 = curr_breadth.get("above_200dma_count")
        prev_200 = prev_breadth.get("above_200dma_count")
        if curr_200 is not None and prev_200 is not None:
            delta["breadth_change"] = {
                "above_200dma_previous": prev_200,
                "above_200dma_current": curr_200,
                "above_200dma_change": curr_200 - prev_200,
            }

    # COT signal changes
    delta["cot_changes"] = _compare_cot(
        report.get("cot_positioning"), prev_report.get("cot_positioning")
    )

    # Fear & Greed change
    sentiment_delta = _compare_sentiment(
        report.get("crypto_sentiment"), prev_report.get("crypto_sentiment")
    )
    if sentiment_delta:
        delta["fear_greed_change"] = sentiment_delta

    # New stale warnings
    delta["new_stale_warnings"] = _detect_new_stale_warnings(current_macro, prev_macro)

    # Summary counts
    sig_count = (
        len(delta.get("significant_macro_changes", []))
        + len(delta.get("market_signal_changes", []))
        + len(delta.get("cot_changes", []))
        + (1 if sentiment_delta and abs(sentiment_delta.get("change", 0)) >= 10 else 0)
        + len(delta.get("new_stale_warnings", []))
    )
    delta["total_significant_changes"] = sig_count

    return delta
