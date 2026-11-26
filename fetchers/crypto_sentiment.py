import logging

import requests

logger = logging.getLogger("finance_agent")


def fetch_coingecko_global() -> dict | None:
    """Fetch global crypto market data from CoinGecko (no API key needed).

    Returns dict with total market cap, BTC/ETH dominance, 24h volume,
    and market cap change percentage.
    """
    url = "https://api.coingecko.com/api/v3/global"
    try:
        resp = requests.get(url, timeout=15)
        if resp.status_code != 200:
            logger.warning("CoinGecko global: HTTP %d", resp.status_code)
            return None
        data = resp.json().get("data", {})
        return {
            "total_market_cap_usd": data.get("total_market_cap", {}).get("usd"),
            "total_volume_24h_usd": data.get("total_volume", {}).get("usd"),
            "btc_dominance_pct": data.get("market_cap_percentage", {}).get("btc"),
            "eth_dominance_pct": data.get("market_cap_percentage", {}).get("eth"),
            "market_cap_change_24h_pct": data.get("market_cap_change_percentage_24h_usd"),
        }
    except Exception as exc:
        logger.error("CoinGecko global fetch error: %s", exc)
        return None


def fetch_fear_greed_index() -> dict | None:
    """Fetch Crypto Fear & Greed Index from alternative.me (no API key needed).

    Returns dict with current value (0-100), classification, and 30-day history.
    """
    url = "https://api.alternative.me/fng/?limit=30"
    try:
        resp = requests.get(url, timeout=15)
        if resp.status_code != 200:
            logger.warning("Fear & Greed: HTTP %d", resp.status_code)
            return None
        data = resp.json().get("data", [])
        if not data:
            return None

        current = data[0]
        value = int(current.get("value", 50))
        classification = current.get("value_classification", "Unknown")

        # 30-day average
        values = [int(d.get("value", 50)) for d in data if d.get("value")]
        avg_30d = round(sum(values) / len(values), 1) if values else None

        return {
            "value": value,
            "classification": classification,
            "avg_30d": avg_30d,
            "timestamp": current.get("timestamp"),
            "history_count": len(values),
        }
    except Exception as exc:
        logger.error("Fear & Greed fetch error: %s", exc)
        return None


def fetch_crypto_sentiment() -> dict:
    """Fetch all crypto sentiment data. Returns combined dict."""
    result = {}

    global_data = fetch_coingecko_global()
    if global_data:
        result["global_market"] = global_data
        logger.info("CoinGecko global: BTC dominance %.1f%%", global_data.get("btc_dominance_pct", 0) or 0)

    fng = fetch_fear_greed_index()
    if fng:
        result["fear_greed"] = fng
        logger.info("Fear & Greed Index: %d (%s)", fng["value"], fng["classification"])

    return result
