import logging

import pandas as pd

logger = logging.getLogger("finance_agent")

# Convert weekly signal periods to daily trading bars
_TRADING_DAYS_PER_WEEK = 5
_MA_WEEKS = 40
_MOM_WEEKS = 12
_MA_WINDOW = _MA_WEEKS * _TRADING_DAYS_PER_WEEK      # 200 trading days
_MOM_WINDOW = _MOM_WEEKS * _TRADING_DAYS_PER_WEEK    # 60 trading days


def _latest(series: pd.Series) -> float | None:
    try:
        return float(series.dropna().iloc[-1])
    except Exception:
        return None


def _ma(series: pd.Series, window: int) -> float | None:
    try:
        s = series.dropna().rolling(window=window).mean()
        return float(s.iloc[-1]) if len(s) >= window else None
    except Exception:
        return None


def _pct_change(series: pd.Series, periods: int) -> float | None:
    try:
        s = series.dropna()
        if len(s) <= periods:
            return None
        return float((s.iloc[-1] / s.iloc[-(periods + 1)] - 1) * 100)
    except Exception:
        return None


def compute_pivot_signals(assets_data: dict[str, pd.DataFrame]) -> dict:
    """Compute simple pivot signals for long-horizon investing.

    Uses daily bars converted to weekly-equivalent windows:
    40-week MA = 200-day MA, 12-week momentum = 60-day momentum.
    """
    out: dict = {"signals": [], "metrics": {}}

    def _get(t: str) -> pd.DataFrame | None:
        return assets_data.get(t)

    spy = _get("SPY")
    hyg = _get("HYG")
    iwm = _get("IWM")
    qqq = _get("QQQ")
    uup = _get("UUP")
    gld = _get("GLD")

    # SPY 40-week trend (200-day MA)
    spy_last = None
    spy_ma = None
    if spy is not None and not spy.empty:
        spy_close = spy["Close"]
        spy_ma = _ma(spy_close, _MA_WINDOW)
        spy_last = _latest(spy_close)
        risk_on = spy_last is not None and spy_ma is not None and spy_last > spy_ma
        out["metrics"].update({"SPY_last": spy_last, "SPY_MA200": spy_ma})
        out["signals"].append({
            "name": "Risk-On (SPY > 40w MA)",
            "active": bool(risk_on),
            "detail": f"SPY {round(spy_last, 2) if spy_last else 'NA'} vs 200d MA {round(spy_ma, 2) if spy_ma else 'NA'}",
        })

    # HYG momentum (12-week = 60-day)
    if hyg is not None and not hyg.empty:
        hyg_mom = _pct_change(hyg["Close"], _MOM_WINDOW)
        out["metrics"]["HYG_12w_mom_pct"] = hyg_mom
        out["signals"].append({
            "name": "Credit Momentum (HYG 12w)",
            "active": bool(hyg_mom is not None and hyg_mom > 0),
            "detail": f"{round(hyg_mom, 2)}%" if hyg_mom is not None else "NA",
        })

    # IWM breadth confirmation (40-week = 200-day MA)
    if iwm is not None and not iwm.empty:
        iwm_close = iwm["Close"]
        iwm_ma = _ma(iwm_close, _MA_WINDOW)
        iwm_last = _latest(iwm_close)
        breadth = iwm_last is not None and iwm_ma is not None and iwm_last > iwm_ma
        out["metrics"].update({"IWM_last": iwm_last, "IWM_MA200": iwm_ma})
        out["signals"].append({
            "name": "Breadth Confirmation (IWM > 40w MA)",
            "active": bool(breadth),
            "detail": f"IWM {round(iwm_last, 2) if iwm_last else 'NA'} vs 200d MA {round(iwm_ma, 2) if iwm_ma else 'NA'}",
        })

    # Dollar headwind (40-week = 200-day MA)
    if uup is not None and not uup.empty:
        uup_close = uup["Close"]
        uup_ma = _ma(uup_close, _MA_WINDOW)
        uup_last = _latest(uup_close)
        headwind = uup_last is not None and uup_ma is not None and uup_last > uup_ma
        out["metrics"].update({"UUP_last": uup_last, "UUP_MA200": uup_ma})
        out["signals"].append({
            "name": "Dollar Headwind (UUP > 40w MA)",
            "active": bool(headwind),
            "detail": f"UUP {round(uup_last, 2) if uup_last else 'NA'} vs 200d MA {round(uup_ma, 2) if uup_ma else 'NA'}",
        })

    # Defensive regime (GLD above 200d MA while SPY below)
    if gld is not None and not gld.empty and spy is not None and not spy.empty:
        gld_last = _latest(gld["Close"])
        gld_ma = _ma(gld["Close"], _MA_WINDOW)
        gld_up = gld_last is not None and gld_ma is not None and gld_last > gld_ma
        spy_down = spy_last is not None and spy_ma is not None and spy_last < spy_ma
        out["signals"].append({
            "name": "Defensive Regime (GLD up, SPY down)",
            "active": bool(gld_up and spy_down),
            "detail": "GLD above 200d MA while SPY below 200d MA",
        })

    # Growth tilt (12-week = 60-day momentum comparison)
    if qqq is not None and not qqq.empty and spy is not None and not spy.empty:
        qqq_mom = _pct_change(qqq["Close"], _MOM_WINDOW)
        spy_mom = _pct_change(spy["Close"], _MOM_WINDOW)
        tilt = qqq_mom is not None and spy_mom is not None and qqq_mom > spy_mom
        out["metrics"].update({"QQQ_12w": qqq_mom, "SPY_12w": spy_mom})
        out["signals"].append({
            "name": "Growth Tilt (QQQ > SPY 12w)",
            "active": bool(tilt),
            "detail": f"QQQ {round(qqq_mom, 2) if qqq_mom is not None else 'NA'}% vs SPY {round(spy_mom, 2) if spy_mom is not None else 'NA'}%",
        })

    return out
