import json
import logging
import os
import time
from datetime import datetime, timedelta

import requests

from config.settings import FMP_API_KEY, TIINGO_CACHE_DIR

logger = logging.getLogger("finance_agent")

_BASE_URL = "https://financialmodelingprep.com/api/v3"
_CACHE_TTL_HOURS = 12


def _cache_path(ticker: str) -> str:
    os.makedirs(TIINGO_CACHE_DIR, exist_ok=True)
    return os.path.join(TIINGO_CACHE_DIR, f"fmp_{ticker}.json")


def _read_cache(path: str) -> dict | None:
    if not os.path.exists(path):
        return None
    try:
        mtime = datetime.fromtimestamp(os.path.getmtime(path))
        if datetime.now() - mtime > timedelta(hours=_CACHE_TTL_HOURS):
            return None
        with open(path, "r") as f:
            return json.load(f)
    except Exception:
        return None


def _write_cache(path: str, data: dict):
    try:
        with open(path, "w") as f:
            json.dump(data, f)
    except Exception as exc:
        logger.warning("Failed to write FMP cache %s: %s", path, exc)


def _fetch_key_metrics_ttm(ticker: str) -> dict | None:
    """Fetch TTM key metrics for a single ticker from FMP."""
    if not FMP_API_KEY:
        return None

    cache = _cache_path(ticker)
    cached = _read_cache(cache)
    if cached is not None:
        logger.info("FMP cache hit: %s", ticker)
        return cached

    url = f"{_BASE_URL}/key-metrics-ttm/{ticker}"
    params = {"apikey": FMP_API_KEY}

    for attempt in range(3):
        try:
            if attempt > 0:
                time.sleep(1.0 * (2 ** attempt))
            resp = requests.get(url, params=params, timeout=15)
            if resp.status_code == 200:
                data = resp.json()
                if data and isinstance(data, list):
                    result = data[0]
                    _write_cache(cache, result)
                    return result
                logger.warning("FMP empty response for %s", ticker)
                return None
            if resp.status_code == 429:
                logger.warning("FMP rate limited, retrying for %s (attempt %d)", ticker, attempt + 1)
                continue
            logger.warning("FMP HTTP %d for %s", resp.status_code, ticker)
            return None
        except requests.RequestException as exc:
            logger.warning("FMP request error for %s: %s", ticker, exc)

    return None


def fetch_valuations(tickers: list[str]) -> list[dict]:
    """Fetch valuation data for a list of tickers.

    Returns list of dicts with key valuation metrics per ticker.
    Skips gracefully if FMP_API_KEY is not set.
    """
    if not FMP_API_KEY:
        logger.info("FMP_API_KEY not set, skipping valuation data")
        return []

    results = []
    for ticker in tickers:
        logger.info("Fetching FMP metrics for %s ...", ticker)
        metrics = _fetch_key_metrics_ttm(ticker)
        if not metrics:
            continue

        result = {
            "ticker": ticker,
            "pe_ratio": metrics.get("peRatioTTM"),
            "pb_ratio": metrics.get("pbRatioTTM"),
            "ev_to_ebitda": metrics.get("enterpriseValueOverEBITDATTM"),
            "dividend_yield": metrics.get("dividendYieldTTM"),
            "earnings_yield": metrics.get("earningsYieldTTM"),
            "roe": metrics.get("roeTTM"),
            "debt_to_equity": metrics.get("debtToEquityTTM"),
            "revenue_per_share": metrics.get("revenuePerShareTTM"),
            "net_income_per_share": metrics.get("netIncomePerShareTTM"),
        }
        results.append(result)
        logger.info("FMP %s: P/E=%.1f, EY=%.2f%%",
                     ticker,
                     result["pe_ratio"] or 0,
                     (result["earnings_yield"] or 0) * 100)

    return results
