import logging
from typing import Any

import pandas as pd

logger = logging.getLogger("finance_agent")

try:
    import yfinance as yf
except Exception:  # pragma: no cover - optional dependency
    yf = None


def _safe_float(value: Any) -> float | None:
    try:
        if value is None or (isinstance(value, float) and pd.isna(value)):
            return None
        return float(value)
    except Exception:
        return None


def _options_summary(chain: Any, side_name: str) -> dict[str, Any]:
    frame = getattr(chain, side_name, None)
    if frame is None or frame.empty:
        return {
            "contracts": 0,
            "open_interest_total": 0,
            "volume_total": 0,
            "iv_mean": None,
            "iv_p25": None,
            "iv_p50": None,
            "iv_p75": None,
        }

    iv = pd.to_numeric(frame.get("impliedVolatility"), errors="coerce")
    oi = pd.to_numeric(frame.get("openInterest"), errors="coerce").fillna(0)
    vol = pd.to_numeric(frame.get("volume"), errors="coerce").fillna(0)

    iv_clean = iv.dropna()
    return {
        "contracts": int(len(frame)),
        "open_interest_total": int(oi.sum()),
        "volume_total": int(vol.sum()),
        "iv_mean": _safe_float(iv_clean.mean()) if not iv_clean.empty else None,
        "iv_p25": _safe_float(iv_clean.quantile(0.25)) if not iv_clean.empty else None,
        "iv_p50": _safe_float(iv_clean.quantile(0.5)) if not iv_clean.empty else None,
        "iv_p75": _safe_float(iv_clean.quantile(0.75)) if not iv_clean.empty else None,
    }


def _collect_quote_fields(info: dict[str, Any], fast_info: Any) -> dict[str, Any]:
    out: dict[str, Any] = {
        "currency": info.get("currency"),
        "exchange": info.get("exchange"),
        "market_cap": info.get("marketCap"),
        "shares_outstanding": info.get("sharesOutstanding"),
        "float_shares": info.get("floatShares"),
        "trailing_pe": _safe_float(info.get("trailingPE")),
        "forward_pe": _safe_float(info.get("forwardPE")),
        "price_to_book": _safe_float(info.get("priceToBook")),
        "trailing_eps": _safe_float(info.get("trailingEps")),
        "forward_eps": _safe_float(info.get("forwardEps")),
        "profit_margins": _safe_float(info.get("profitMargins")),
        "operating_margins": _safe_float(info.get("operatingMargins")),
        "return_on_equity": _safe_float(info.get("returnOnEquity")),
        "return_on_assets": _safe_float(info.get("returnOnAssets")),
        "debt_to_equity": _safe_float(info.get("debtToEquity")),
        "beta": _safe_float(info.get("beta")),
        "dividend_yield": _safe_float(info.get("dividendYield")),
        "earnings_growth": _safe_float(info.get("earningsGrowth")),
        "revenue_growth": _safe_float(info.get("revenueGrowth")),
        "fifty_two_week_high": _safe_float(info.get("fiftyTwoWeekHigh")),
        "fifty_two_week_low": _safe_float(info.get("fiftyTwoWeekLow")),
    }

    try:
        if fast_info is not None:
            out["last_price"] = _safe_float(getattr(fast_info, "last_price", None))
            out["day_high"] = _safe_float(getattr(fast_info, "day_high", None))
            out["day_low"] = _safe_float(getattr(fast_info, "day_low", None))
            out["year_high"] = _safe_float(getattr(fast_info, "year_high", None))
            out["year_low"] = _safe_float(getattr(fast_info, "year_low", None))
            out["ten_day_average_volume"] = _safe_float(getattr(fast_info, "ten_day_average_volume", None))
            out["three_month_average_volume"] = _safe_float(getattr(fast_info, "three_month_average_volume", None))
    except Exception:
        pass

    return out


def fetch_yfinance_quant_data(
    tickers: list[str],
    options_expiries_limit: int = 3,
) -> dict[str, Any]:
    """Fetch quant-relevant fundamentals/options metadata from yfinance.

    Returns a mapping ticker -> quant metadata. If yfinance is unavailable,
    returns an empty dict and logs a warning.
    """
    if yf is None:
        logger.warning("yfinance not available; skipping yfinance quant dataset")
        return {}

    out: dict[str, Any] = {}
    for ticker in tickers:
        try:
            tk = yf.Ticker(ticker)
            info = tk.info or {}
            fast_info = None
            try:
                fast_info = tk.fast_info
            except Exception:
                fast_info = None

            entry: dict[str, Any] = {
                "quote_fundamentals": _collect_quote_fields(info, fast_info),
                "options_chain": {"expirations": []},
            }

            expirations = []
            try:
                expirations = list(tk.options or [])
            except Exception:
                expirations = []

            for exp in expirations[: max(0, options_expiries_limit)]:
                try:
                    chain = tk.option_chain(exp)
                    calls = _options_summary(chain, "calls")
                    puts = _options_summary(chain, "puts")
                    entry["options_chain"]["expirations"].append(
                        {
                            "expiration": exp,
                            "calls": calls,
                            "puts": puts,
                            "put_call_oi_ratio": (
                                round(puts["open_interest_total"] / calls["open_interest_total"], 4)
                                if calls["open_interest_total"] > 0
                                else None
                            ),
                        }
                    )
                except Exception as exc:
                    logger.warning("Options fetch failed for %s %s: %s", ticker, exp, exc)

            out[ticker] = entry
        except Exception as exc:
            logger.warning("yfinance fetch failed for %s: %s", ticker, exc)

    return out
