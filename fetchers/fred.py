import logging
import time
import random

import pandas as pd
from fredapi import Fred

from config.settings import FRED_API_KEY

logger = logging.getLogger("finance_agent")

_fred = Fred(api_key=FRED_API_KEY)


def get_fred_data(series_id: str, start: str, end: str, max_retries: int = 3) -> pd.Series:
    """Retrieve a time series from FRED with retry/backoff."""
    for attempt in range(max_retries):
        try:
            series = _fred.get_series(series_id, start, end)
            logger.info("Fetched FRED %s — %d data points", series_id, len(series))
            return series
        except Exception as exc:
            if attempt < max_retries - 1:
                sleep = (2 ** attempt) + random.uniform(0, 0.5)
                logger.warning(
                    "Retry %d/%d for FRED %s: %s (sleeping %.1fs)",
                    attempt + 1, max_retries, series_id, exc, sleep,
                )
                time.sleep(sleep)
            else:
                logger.error("Failed to fetch FRED %s after %d attempts: %s", series_id, max_retries, exc)
    return pd.Series(dtype=float)


def get_all_macro_data(indicators: dict[str, dict], start: str, end: str) -> list[dict]:
    """Fetch and summarize all macro indicators from FRED.

    ``indicators`` maps human-readable names to dicts with at least
    ``series_id`` and ``frequency`` keys.
    """
    from processors.technical import summarize_macro_indicator

    summaries = []
    for name, meta in indicators.items():
        series_id = meta["series_id"]
        frequency = meta["frequency"]
        data = get_fred_data(series_id, start, end)
        if not data.empty:
            summary = summarize_macro_indicator(data, name, series_id, frequency)
            if summary:
                summaries.append(summary)
        else:
            logger.warning("No data returned for %s (%s)", name, series_id)
    return summaries


def get_all_macro_data_with_series(
    indicators: dict[str, dict], start: str, end: str
) -> tuple[list[dict], dict[str, dict]]:
    """Fetch/summarize macro indicators and return full historical series.

    Returns:
    - summaries: list of summary dicts for insight generation
    - histories: mapping indicator name -> metadata + full historical records
    """
    from processors.technical import summarize_macro_indicator

    summaries: list[dict] = []
    histories: dict[str, dict] = {}

    for name, meta in indicators.items():
        series_id = meta["series_id"]
        frequency = meta["frequency"]
        data = get_fred_data(series_id, start, end)
        if data.empty:
            logger.warning("No data returned for %s (%s)", name, series_id)
            continue

        summary = summarize_macro_indicator(data, name, series_id, frequency)
        if summary:
            summaries.append(summary)

        records = [
            {
                "date": idx.strftime("%Y-%m-%d"),
                "value": None if pd.isna(val) else float(val),
            }
            for idx, val in data.sort_index().items()
        ]
        histories[name] = {
            "series_id": series_id,
            "frequency": frequency,
            "records": records,
        }

    return summaries, histories
