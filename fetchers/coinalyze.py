import logging

import requests

from config.settings import COINALYZE_API_KEY

logger = logging.getLogger("finance_agent")

_BASE_URL = "https://api.coinalyze.net/v1"

_SYMBOLS = {
    "BTC": "BTCUSD_PERP.A",
    "ETH": "ETHUSD_PERP.A",
}


def _fetch(endpoint: str, symbols: str) -> dict | None:
    """Generic Coinalyze API GET request."""
    if not COINALYZE_API_KEY:
        return None

    url = f"{_BASE_URL}/{endpoint}"
    params = {"symbols": symbols, "api_key": COINALYZE_API_KEY}

    try:
        resp = requests.get(url, params=params, timeout=15)
        if resp.status_code == 200:
            data = resp.json()
            if data and isinstance(data, list):
                return data[0]
            return None
        logger.warning("Coinalyze %s: HTTP %d", endpoint, resp.status_code)
        return None
    except requests.RequestException as exc:
        logger.error("Coinalyze %s error: %s", endpoint, exc)
        return None


def fetch_crypto_derivatives() -> dict:
    """Fetch BTC and ETH funding rates and open interest from Coinalyze.

    Skips gracefully if COINALYZE_API_KEY is not set.
    Returns dict keyed by asset (BTC, ETH) with funding_rate and open_interest.
    """
    if not COINALYZE_API_KEY:
        logger.info("COINALYZE_API_KEY not set, skipping crypto derivatives")
        return {}

    results = {}
    for asset, symbol in _SYMBOLS.items():
        logger.info("Fetching Coinalyze data for %s ...", asset)

        funding = _fetch("current-funding-rate", symbol)
        oi = _fetch("current-open-interest", symbol)

        entry = {}
        if funding:
            rate = funding.get("value") or funding.get("fundingRate")
            if rate is not None:
                entry["funding_rate"] = rate
                if rate > 0.01:
                    entry["funding_signal"] = "High Positive (crowded long)"
                elif rate > 0:
                    entry["funding_signal"] = "Positive (mild long bias)"
                elif rate < -0.01:
                    entry["funding_signal"] = "Negative (contrarian bullish)"
                else:
                    entry["funding_signal"] = "Slightly Negative"

        if oi:
            oi_value = oi.get("value") or oi.get("openInterest")
            if oi_value is not None:
                entry["open_interest"] = oi_value

        if entry:
            results[asset] = entry
            logger.info("Coinalyze %s: funding=%.4f, OI=%s",
                         asset,
                         entry.get("funding_rate", 0),
                         entry.get("open_interest", "N/A"))

    return results
