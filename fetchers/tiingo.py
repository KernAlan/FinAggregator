import json
import logging
import os
import time
import random
from datetime import datetime, timedelta

import pandas as pd
import requests

from config.settings import (
    TIINGO_API_KEY,
    TIINGO_CACHE_DIR,
    TIINGO_CACHE_TTL_HOURS,
    TIINGO_SLEEP_SECONDS,
)
from config.assets import CRYPTO_TICKERS

logger = logging.getLogger("finance_agent")

_BASE_EOD = "https://api.tiingo.com/tiingo/daily"
_BASE_CRYPTO = "https://api.tiingo.com/tiingo/crypto/prices"
_HEADERS = {"Content-Type": "application/json", "Authorization": f"Token {TIINGO_API_KEY}"}


def _ensure_cache_dir():
    os.makedirs(TIINGO_CACHE_DIR, exist_ok=True)


def _cache_path(ticker: str, start_date: str, end_date: str) -> str:
    safe = ticker.replace("/", "_").replace("^", "_")
    return os.path.join(TIINGO_CACHE_DIR, f"{safe}_{start_date}_{end_date}.json")


def _read_cache(path: str) -> pd.DataFrame | None:
    if not os.path.exists(path):
        return None
    try:
        mtime = datetime.fromtimestamp(os.path.getmtime(path))
        if datetime.now() - mtime > timedelta(hours=TIINGO_CACHE_TTL_HOURS):
            return None
        with open(path, "r") as f:
            data = json.load(f)
        if not data:
            return None
        df = pd.DataFrame(data)
        df["date"] = pd.to_datetime(df["date"])
        df.set_index("date", inplace=True)
        df.index = df.index.tz_localize(None)
        logger.info("Cache hit: %s", path)
        return df
    except Exception:
        return None


def _write_cache(path: str, data: list):
    try:
        _ensure_cache_dir()
        with open(path, "w") as f:
            json.dump(data, f)
    except Exception as exc:
        logger.warning("Failed to write cache %s: %s", path, exc)


def _request_with_retry(url: str, params: dict, max_retries: int = 3) -> list | None:
    for attempt in range(max_retries):
        try:
            if attempt > 0 or TIINGO_SLEEP_SECONDS > 0:
                sleep = TIINGO_SLEEP_SECONDS * (2 ** attempt) + random.uniform(0, 0.3)
                time.sleep(sleep)
            resp = requests.get(url, headers=_HEADERS, params=params, timeout=30)
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code == 429:
                logger.warning("Rate limited (429), retrying (attempt %d/%d)", attempt + 1, max_retries)
                continue
            logger.warning("HTTP %d for %s (attempt %d/%d)", resp.status_code, url, attempt + 1, max_retries)
        except requests.RequestException as exc:
            logger.warning("Request error: %s (attempt %d/%d)", exc, attempt + 1, max_retries)
    return None


def _validate_df(df: pd.DataFrame, ticker: str) -> pd.DataFrame:
    if df.empty:
        logger.warning("Empty data for %s", ticker)
        return df
    if "Close" not in df.columns:
        logger.warning("No 'Close' column for %s, available: %s", ticker, list(df.columns))
        return pd.DataFrame()
    if (df["Close"] < 0).any():
        logger.warning("Negative prices detected for %s", ticker)
    last_date = df.index[-1]
    if (datetime.now() - pd.Timestamp(last_date).to_pydatetime()).days > 5:
        logger.warning("Stale data for %s — last date: %s", ticker, last_date)
    return df


def get_daily_data(ticker: str, start_date: str, end_date: str) -> pd.DataFrame:
    """Fetch EOD stock/ETF data from Tiingo."""
    cache = _cache_path(ticker, start_date, end_date)
    cached = _read_cache(cache)
    if cached is not None and not cached.empty:
        return _normalize_eod(cached, ticker)

    url = f"{_BASE_EOD}/{ticker}/prices"
    params = {"startDate": start_date, "endDate": end_date, "token": TIINGO_API_KEY}
    data = _request_with_retry(url, params)
    if not data:
        logger.error("Failed to fetch daily data for %s", ticker)
        return pd.DataFrame()

    _write_cache(cache, data)
    df = pd.DataFrame(data)
    df["date"] = pd.to_datetime(df["date"])
    df.set_index("date", inplace=True)
    df.index = df.index.tz_localize(None)
    return _normalize_eod(df, ticker)


def _normalize_eod(df: pd.DataFrame, ticker: str) -> pd.DataFrame:
    rename = {}
    if "adjClose" in df.columns:
        rename["adjClose"] = "Close"
    elif "close" in df.columns:
        rename["close"] = "Close"
    if "adjOpen" in df.columns:
        rename["adjOpen"] = "Open"
    elif "open" in df.columns:
        rename["open"] = "Open"
    if "adjHigh" in df.columns:
        rename["adjHigh"] = "High"
    elif "high" in df.columns:
        rename["high"] = "High"
    if "adjLow" in df.columns:
        rename["adjLow"] = "Low"
    elif "low" in df.columns:
        rename["low"] = "Low"
    if "adjVolume" in df.columns:
        rename["adjVolume"] = "Volume"
    elif "volume" in df.columns:
        rename["volume"] = "Volume"
    if rename:
        df = df.rename(columns=rename)
    return _validate_df(df, ticker)


def get_crypto_daily(symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
    """Fetch daily crypto data from Tiingo."""
    cache = _cache_path(symbol, start_date, end_date)
    cached = _read_cache(cache)
    if cached is not None and not cached.empty:
        return _normalize_crypto(cached, symbol)

    params = {
        "tickers": symbol,
        "startDate": start_date,
        "endDate": end_date,
        "resampleFreq": "1day",
        "token": TIINGO_API_KEY,
    }
    data = _request_with_retry(_BASE_CRYPTO, params)
    if not data:
        logger.error("Failed to fetch crypto data for %s", symbol)
        return pd.DataFrame()

    try:
        price_data = data[0]["priceData"]
    except (IndexError, KeyError, TypeError):
        logger.error("Unexpected crypto response for %s", symbol)
        return pd.DataFrame()

    _write_cache(cache, price_data)
    df = pd.DataFrame(price_data)
    df["date"] = pd.to_datetime(df["date"])
    df.set_index("date", inplace=True)
    df.index = df.index.tz_localize(None)
    return _normalize_crypto(df, symbol)


def _normalize_crypto(df: pd.DataFrame, symbol: str) -> pd.DataFrame:
    rename = {}
    for col in ("close", "open", "high", "low", "volume"):
        if col in df.columns:
            rename[col] = col.capitalize()
    if rename:
        df = df.rename(columns=rename)
    return _validate_df(df, symbol)


def get_bulk_data(tickers: list[str], start_date: str, end_date: str) -> dict[str, pd.DataFrame]:
    """Fetch data for all tickers, routing crypto vs stock/ETF automatically."""
    result: dict[str, pd.DataFrame] = {}
    for ticker in tickers:
        logger.info("Fetching %s ...", ticker)
        if ticker.lower() in CRYPTO_TICKERS:
            df = get_crypto_daily(ticker.lower(), start_date, end_date)
        else:
            df = get_daily_data(ticker, start_date, end_date)
        if not df.empty:
            result[ticker] = df
        else:
            logger.warning("No data returned for %s", ticker)
    return result
