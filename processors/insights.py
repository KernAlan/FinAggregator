import datetime
import logging

from utils.serialization import to_python

logger = logging.getLogger("finance_agent")

_SP500 = "SPY"
_TECH_ETF = "XLK"
_MAG7 = ["AAPL", "MSFT", "GOOGL", "AMZN", "META", "TSLA", "NVDA"]
_BTC = "btcusd"
_ETH = "ethusd"

# Staleness thresholds (days) by data frequency
_STALE_DAYS = {
    "daily": 7,
    "weekly": 21,
    "monthly": 60,
    "quarterly": 120,
    "unknown": 90,
}


def _find(summaries, ticker):
    return next((s for s in summaries if s["ticker"] == ticker), None)


def _macro(macro_summaries, name):
    return next((m for m in macro_summaries if m["name"] == name), None)


def _stale_tag(entry: dict) -> str:
    """Return staleness warning suffix if data is too old for its frequency."""
    if entry is None:
        return ""
    days = entry.get("days_since_update")
    freq = entry.get("frequency", "unknown")
    threshold = _STALE_DAYS.get(freq, 90)
    if days is not None and days > threshold:
        return f" [STALE: last updated {entry.get('date', '?')}]"
    return ""


def _build_momentum_ranking(market_summaries: list[dict]) -> list[dict]:
    """Rank all assets by quarterly return, descending."""
    ranked = []
    for s in market_summaries:
        qr = s.get("returns", {}).get("quarterly")
        if qr is not None:
            ranked.append({
                "ticker": s["ticker"],
                "name": s["name"],
                "quarterly_return": to_python(qr),
            })
    ranked.sort(key=lambda x: x["quarterly_return"], reverse=True)
    return ranked


def _build_breadth(market_summaries: list[dict]) -> dict:
    """Calculate market breadth from available price-to-MA ratios."""
    above_200 = 0
    total_200 = 0
    above_50 = 0
    total_50 = 0

    for s in market_summaries:
        tech = s.get("technical_indicators", {})
        if "Price_to_MA200" in tech:
            total_200 += 1
            if tech["Price_to_MA200"] > 1.0:
                above_200 += 1
        if "Price_to_MA50" in tech:
            total_50 += 1
            if tech["Price_to_MA50"] > 1.0:
                above_50 += 1

    return {
        "above_200dma_pct": round(above_200 / total_200 * 100, 1) if total_200 > 0 else None,
        "above_200dma_count": above_200,
        "above_200dma_total": total_200,
        "above_50dma_pct": round(above_50 / total_50 * 100, 1) if total_50 > 0 else None,
        "above_50dma_count": above_50,
        "above_50dma_total": total_50,
    }


def _generate_cot_insights(cot_data: list[dict]) -> list[str]:
    """Generate insights from CFTC COT positioning data."""
    insights = []
    if not cot_data:
        return insights
    extremes = [c for c in cot_data if c.get("signal") in ("Crowded Long", "Crowded Short")]
    if extremes:
        for c in extremes:
            insights.append(
                f"COT Extreme: {c['contract']} — {c['signal']} "
                f"(net {c['net_position']:,}, {c['percentile']}th percentile)"
            )
    else:
        elevated = [c for c in cot_data if "Elevated" in c.get("signal", "")]
        for c in elevated:
            insights.append(
                f"COT Positioning: {c['contract']} — {c['signal']} "
                f"(net {c['net_position']:,}, {c['percentile']}th percentile)"
            )
    return insights


def _generate_crypto_sentiment_insights(crypto_sentiment: dict) -> list[str]:
    """Generate insights from crypto sentiment data."""
    insights = []
    fng = crypto_sentiment.get("fear_greed")
    if fng:
        value = fng["value"]
        classification = fng["classification"]
        avg = fng.get("avg_30d")
        if value <= 20:
            signal = "Extreme Fear — historically good long-term entry"
        elif value >= 80:
            signal = "Extreme Greed — consider reducing or holding"
        else:
            signal = classification
        msg = f"Crypto Fear & Greed: {value} ({signal})"
        if avg is not None:
            msg += f", 30d avg: {avg}"
        insights.append(msg)

    gm = crypto_sentiment.get("global_market")
    if gm:
        btc_dom = gm.get("btc_dominance_pct")
        if btc_dom is not None:
            if btc_dom > 60:
                signal = "High BTC dominance (risk-off in crypto)"
            elif btc_dom < 40:
                signal = "Low BTC dominance (altseason)"
            else:
                signal = "Moderate"
            insights.append(f"BTC Dominance: {round(btc_dom, 1)}% ({signal})")
        cap_change = gm.get("market_cap_change_24h_pct")
        if cap_change is not None:
            insights.append(f"Crypto Market Cap 24h Change: {round(cap_change, 1)}%")
    return insights


def _generate_valuation_insights(valuations: list[dict], macro_summaries: list[dict]) -> list[str]:
    """Generate insights from FMP valuation data."""
    insights = []
    if not valuations:
        return insights

    spy_val = next((v for v in valuations if v["ticker"] == "SPY"), None)
    if spy_val and spy_val.get("earnings_yield") is not None:
        ey = spy_val["earnings_yield"]
        treasury_10y = next((m for m in macro_summaries if m["name"] == "10-Year Treasury Rate"), None)
        if treasury_10y and treasury_10y.get("current_value") is not None:
            t10 = to_python(treasury_10y["current_value"])
            erp = round((ey * 100) - t10, 2)
            if erp < 0:
                status = "Negative — bonds more attractive than stocks"
            elif erp < 2:
                status = "Narrow — stocks expensive relative to bonds"
            else:
                status = "Normal"
            insights.append(f"Equity Risk Premium: {erp}% (Earnings Yield {round(ey * 100, 1)}% - 10Y {t10}%) — {status}")

        pe = spy_val.get("pe_ratio")
        if pe is not None:
            if pe > 25:
                status = "Elevated"
            elif pe < 15:
                status = "Cheap"
            else:
                status = "Fair"
            insights.append(f"Market P/E (SPY TTM): {round(pe, 1)} ({status})")

    # Individual stock highlights (if available)
    non_spy = [v for v in valuations if v["ticker"] != "SPY" and v.get("pe_ratio")]
    if non_spy:
        highest_pe = max(non_spy, key=lambda x: x["pe_ratio"] or 0)
        lowest_pe = min(non_spy, key=lambda x: x["pe_ratio"] or 999)
        if highest_pe["pe_ratio"] and lowest_pe["pe_ratio"]:
            insights.append(
                f"Valuation Range: {highest_pe['ticker']} P/E {round(highest_pe['pe_ratio'], 1)} "
                f"(highest) vs {lowest_pe['ticker']} P/E {round(lowest_pe['pe_ratio'], 1)} (lowest)"
            )
    return insights


def _generate_crypto_derivatives_insights(crypto_derivs: dict) -> list[str]:
    """Generate insights from crypto derivatives data."""
    insights = []
    if not crypto_derivs:
        return insights
    for asset, data in crypto_derivs.items():
        fr = data.get("funding_rate")
        signal = data.get("funding_signal", "")
        if fr is not None:
            msg = f"{asset} Funding Rate: {round(fr * 100, 4)}%"
            if signal:
                msg += f" — {signal}"
            oi = data.get("open_interest")
            if oi is not None:
                msg += f", OI: ${round(oi / 1e9, 2)}B" if oi > 1e9 else f", OI: ${round(oi / 1e6, 1)}M"
            insights.append(msg)
    return insights


def generate_market_insights(
    macro_summaries: list[dict],
    market_summaries: list[dict],
    correlation_data: tuple,
    cot_data: list[dict] | None = None,
    crypto_sentiment: dict | None = None,
    valuations: list[dict] | None = None,
    crypto_derivatives: dict | None = None,
) -> dict:
    """Generate the final daily report."""
    correlation_matrix, correlation_changes = correlation_data
    report_date = datetime.datetime.today().strftime("%Y-%m-%d")
    insights: list[str] = []

    # 1. Overall market sentiment — VIX from FRED (VIXCLS)
    sp = _find(market_summaries, _SP500)
    vix_macro = _macro(macro_summaries, "VIX")
    if sp:
        sp_trend = sp.get("trend", "Unknown")
        sentiment = "Neutral"
        if vix_macro and vix_macro.get("current_value") is not None:
            vix_val = to_python(vix_macro["current_value"])
            if sp_trend == "Uptrend" and vix_val < 20:
                sentiment = "Bullish"
            elif sp_trend == "Downtrend" and vix_val > 25:
                sentiment = "Bearish"
            elif sp_trend == "Recent Bullish Crossover":
                sentiment = "Cautiously Bullish"
            elif sp_trend == "Recent Bearish Crossover":
                sentiment = "Cautiously Bearish"
            insights.append(f"Market Sentiment: {sentiment} (VIX: {round(vix_val, 1)}){_stale_tag(vix_macro)}")
        else:
            if sp_trend == "Recent Bullish Crossover":
                sentiment = "Cautiously Bullish"
            elif sp_trend == "Recent Bearish Crossover":
                sentiment = "Cautiously Bearish"
            elif sp_trend == "Uptrend":
                sentiment = "Bullish"
            elif sp_trend == "Downtrend":
                sentiment = "Bearish"
            insights.append(f"Market Sentiment: {sentiment}")

    # 2. Financial conditions
    nfci = _macro(macro_summaries, "Financial Conditions (NFCI)")
    if nfci and nfci.get("current_value") is not None:
        v = to_python(nfci["current_value"])
        status = "Tight" if v > 0 else "Loose"
        insights.append(f"Financial Conditions (NFCI): {round(v, 2)} ({status}), Trend: {nfci['trend']}{_stale_tag(nfci)}")

    # 3. Yield curve (10Y - 2Y spread)
    yc = _macro(macro_summaries, "Treasury Yield Curve")
    if yc and yc.get("current_value") is not None:
        v = to_python(yc["current_value"])
        if v < 0:
            status = "INVERTED (recession signal)"
        elif v < 0.5:
            status = "Flat (caution)"
        else:
            status = "Normal"
        insights.append(f"Yield Curve (10Y-2Y): {round(v, 2)}% ({status}), Trend: {yc['trend']}{_stale_tag(yc)}")

    # 4. Fed liquidity plumbing
    fed_assets = _macro(macro_summaries, "Fed Total Assets")
    if fed_assets and "changes" in fed_assets:
        yoy = fed_assets["changes"].get("year_over_year_pct")
        if yoy is not None:
            v = to_python(yoy)
            direction = "Expanding" if v > 0 else "Contracting"
            insights.append(f"Fed Balance Sheet: {direction} ({round(v, 1)}% YoY), Trend: {fed_assets['trend']}{_stale_tag(fed_assets)}")

    # RRPONTSYD is in billions of dollars
    rrp = _macro(macro_summaries, "Reverse Repo Facility")
    if rrp and rrp.get("current_value") is not None:
        v = to_python(rrp["current_value"])
        insights.append(f"Reverse Repo: ${round(v, 1)}B, Trend: {rrp['trend']}{_stale_tag(rrp)}")

    # WTREGEN is in millions of dollars
    tga = _macro(macro_summaries, "Treasury General Account")
    if tga and tga.get("current_value") is not None:
        v = to_python(tga["current_value"])
        insights.append(f"Treasury General Account: ${round(v / 1e3, 0)}B, Trend: {tga['trend']}{_stale_tag(tga)}")

    # 5. Money supply (M2)
    m2 = _macro(macro_summaries, "Money Supply M2")
    if m2 and "changes" in m2:
        yoy = m2["changes"].get("year_over_year_pct")
        if yoy is not None:
            v = to_python(yoy)
            if v < 0:
                status = "Contracting (rare, historically bearish)"
            elif v < 2:
                status = "Slow Growth"
            elif v > 10:
                status = "Rapid Expansion (inflationary)"
            else:
                status = "Normal"
            insights.append(f"Money Supply (M2): {round(v, 1)}% YoY ({status}), Trend: {m2['trend']}{_stale_tag(m2)}")

    # 6. Leading indicators
    permits = _macro(macro_summaries, "Building Permits")
    if permits and "changes" in permits:
        yoy = permits["changes"].get("year_over_year_pct")
        if yoy is not None:
            insights.append(f"Building Permits: {round(to_python(yoy), 1)}% YoY, Trend: {permits['trend']}{_stale_tag(permits)}")

    # 7. GDP growth
    gdp_growth = _macro(macro_summaries, "GDP Growth Rate")
    if gdp_growth and gdp_growth.get("current_value") is not None:
        v = to_python(gdp_growth["current_value"])
        if v < 0:
            status = "Contraction"
        elif v < 1.5:
            status = "Below Trend"
        elif v > 3.5:
            status = "Above Trend"
        else:
            status = "Trend Growth"
        insights.append(f"GDP Growth: {round(v, 1)}% ({status}), Trend: {gdp_growth['trend']}{_stale_tag(gdp_growth)}")

    # 8. Tech sector
    tech = _find(market_summaries, _TECH_ETF)
    if tech and "returns" in tech:
        wr = to_python(tech["returns"].get("weekly", 0) or 0)
        mr = to_python(tech["returns"].get("monthly", 0) or 0)
        yr = to_python(tech["returns"].get("yearly", 0) or 0)
        trend_str = tech.get("trend", "")
        if trend_str:
            insights.append(f"Tech Sector: {trend_str} (W: {wr}%, M: {mr}%, Y: {yr}%)")

    # 9. MAG 7
    mag7 = [s for s in market_summaries if s["ticker"] in _MAG7]
    if mag7:
        monthly_returns = []
        perf_list = []
        for item in mag7:
            ret = item.get("returns", {}).get("monthly")
            if ret is not None:
                r = to_python(ret)
                monthly_returns.append(r)
                perf_list.append((item["name"], r))
        if monthly_returns:
            avg = sum(monthly_returns) / len(monthly_returns)
            insights.append(f"MAG 7 Average Monthly Return: {round(avg, 2)}%")
        if len(perf_list) >= 2:
            perf_list.sort(key=lambda x: x[1])
            insights.append(f"Best MAG 7: {perf_list[-1][0]} ({perf_list[-1][1]}% monthly)")
            insights.append(f"Worst MAG 7: {perf_list[0][0]} ({perf_list[0][1]}% monthly)")

    # 10. Key economic indicators
    inflation = _macro(macro_summaries, "Consumer Price Index (CPI)")
    cpi_yoy = None
    if inflation and "changes" in inflation:
        yoy = inflation["changes"].get("year_over_year_pct")
        if yoy is not None:
            cpi_yoy = to_python(yoy)
            insights.append(f"Inflation (CPI): {round(cpi_yoy, 1)}% year-over-year, Trend: {inflation['trend']}{_stale_tag(inflation)}")

    core_cpi = _macro(macro_summaries, "Core CPI")
    if core_cpi and "changes" in core_cpi:
        yoy = core_cpi["changes"].get("year_over_year_pct")
        if yoy is not None:
            v = to_python(yoy)
            insights.append(f"Core CPI: {round(v, 1)}% YoY, Trend: {core_cpi['trend']}{_stale_tag(core_cpi)}")

    rate = _macro(macro_summaries, "Federal Funds Rate")
    if rate and "current_value" in rate:
        insights.append(f"Federal Funds Rate: {to_python(rate['current_value'])}%, Trend: {rate['trend']}{_stale_tag(rate)}")

    unemp = _macro(macro_summaries, "Unemployment Rate")
    if unemp and "current_value" in unemp:
        insights.append(f"Unemployment Rate: {to_python(unemp['current_value'])}%, Trend: {unemp['trend']}{_stale_tag(unemp)}")

    claims = _macro(macro_summaries, "Initial Jobless Claims")
    if claims and claims.get("current_value") is not None:
        v = to_python(claims["current_value"])
        if v > 300000:
            status = "Elevated (labor weakness)"
        elif v < 200000:
            status = "Very Low (tight labor market)"
        else:
            status = "Normal"
        insights.append(f"Initial Jobless Claims: {round(v / 1000)}K ({status}), Trend: {claims['trend']}{_stale_tag(claims)}")

    wages = _macro(macro_summaries, "Average Hourly Earnings YoY")
    if wages and "changes" in wages:
        yoy = wages["changes"].get("year_over_year_pct")
        if yoy is not None:
            v = to_python(yoy)
            if v > 5:
                status = "Hot (inflationary pressure)"
            elif v > 3:
                status = "Above Target"
            else:
                status = "Moderate"
            insights.append(f"Wage Growth: {round(v, 1)}% YoY ({status}), Trend: {wages['trend']}{_stale_tag(wages)}")

    retail = _macro(macro_summaries, "Retail Sales")
    if retail and "changes" in retail:
        yoy = retail["changes"].get("year_over_year_pct")
        mom = retail["changes"].get("previous_period_pct")
        if yoy is not None:
            insights.append(f"Retail Sales: {round(to_python(yoy), 1)}% YoY, Trend: {retail['trend']}{_stale_tag(retail)}")
        elif mom is not None:
            insights.append(f"Retail Sales: {round(to_python(mom), 1)}% m/m, Trend: {retail['trend']}{_stale_tag(retail)}")

    ip = _macro(macro_summaries, "Industrial Production")
    if ip and "changes" in ip:
        yoy = ip["changes"].get("year_over_year_pct")
        if yoy is not None:
            v = to_python(yoy)
            status = "Expanding" if v > 0 else "Contracting"
            insights.append(f"Industrial Production: {round(v, 1)}% YoY ({status}), Trend: {ip['trend']}{_stale_tag(ip)}")

    # 11. Real yield (TIPS-based from FRED, replacing computed proxy)
    real_yield_10y = _macro(macro_summaries, "10Y Real Yield")
    if real_yield_10y and real_yield_10y.get("current_value") is not None:
        v = to_python(real_yield_10y["current_value"])
        if v < 0:
            status = "Negative (favors gold, crypto, risk assets)"
        elif v < 1.0:
            status = "Low Positive"
        else:
            status = "Positive (favors bonds, cash)"
        insights.append(f"10Y Real Yield (TIPS): {round(v, 2)}% ({status}), Trend: {real_yield_10y['trend']}{_stale_tag(real_yield_10y)}")

    real_yield_5y = _macro(macro_summaries, "5Y Real Yield")
    if real_yield_5y and real_yield_5y.get("current_value") is not None:
        v5 = to_python(real_yield_5y["current_value"])
        insights.append(f"5Y Real Yield (TIPS): {round(v5, 2)}%, Trend: {real_yield_5y['trend']}{_stale_tag(real_yield_5y)}")

    # 12. Stocks vs Bonds context
    treasury_10y = _macro(macro_summaries, "10-Year Treasury Rate")
    if treasury_10y and treasury_10y.get("current_value") is not None and sp:
        t10 = to_python(treasury_10y["current_value"])
        spy_yr = sp.get("returns", {}).get("yearly")
        if spy_yr is not None:
            spy_yr_val = to_python(spy_yr)
            insights.append(f"Stocks vs Bonds: 10Y yield {t10}% vs S&P 500 trailing return {spy_yr_val}%")

    # 13. Consumer sentiment
    consumer = _macro(macro_summaries, "Consumer Sentiment")
    if consumer and consumer.get("current_value") is not None:
        v = to_python(consumer["current_value"])
        if v < 60:
            status = "Very Pessimistic"
        elif v < 80:
            status = "Pessimistic"
        elif v > 100:
            status = "Optimistic"
        else:
            status = "Neutral"
        insights.append(f"Consumer Sentiment: {round(v, 1)} ({status}), Trend: {consumer['trend']}{_stale_tag(consumer)}")

    # 14. Credit spreads
    baa = _macro(macro_summaries, "Corporate Bond Spread")
    if baa and "current_value" in baa:
        v = to_python(baa["current_value"])
        status = "High (Danger)" if v > 4.0 else "Elevated (Warning)" if v > 3.0 else "Normal"
        insights.append(f"Corporate Bond Spread: {round(v, 2)}% ({status}), Trend: {baa['trend']}{_stale_tag(baa)}")

    # 15. Liquidity
    bc = _macro(macro_summaries, "Bank Credit")
    if bc and "changes" in bc:
        yoy = bc["changes"].get("year_over_year_pct")
        if yoy is not None:
            v = to_python(yoy)
            status = "High (Expansionary)" if v > 10.0 else "Low (Restrictive)" if v < 2.0 else "Normal"
            insights.append(f"Bank Credit Growth: {round(v, 1)}% YoY ({status}), Trend: {bc['trend']}{_stale_tag(bc)}")

    # 16. Market breadth
    breadth = _build_breadth(market_summaries)
    if breadth["above_200dma_pct"] is not None:
        pct200 = breadth["above_200dma_pct"]
        status = "Strong" if pct200 > 70 else "Weak" if pct200 < 40 else "Moderate"
        insights.append(
            f"Market Breadth: {pct200}% above 200-DMA ({breadth['above_200dma_count']}/{breadth['above_200dma_total']}) — {status}"
        )
    if breadth["above_50dma_pct"] is not None:
        pct50 = breadth["above_50dma_pct"]
        insights.append(
            f"Short-term Breadth: {pct50}% above 50-DMA ({breadth['above_50dma_count']}/{breadth['above_50dma_total']})"
        )

    # 17. Sector rotation snapshot (full mode)
    _sectors = [
        ("Technology Sector", "XLK"),
        ("Financials", "XLF"),
        ("Energy", "XLE"),
        ("Healthcare", "XLV"),
        ("Consumer Discretionary", "XLY"),
        ("Consumer Staples", "XLP"),
        ("Utilities", "XLU"),
    ]
    sector_perf = []
    for sname, sticker in _sectors:
        s = _find(market_summaries, sticker)
        if s:
            mr = s.get("returns", {}).get("monthly")
            if mr is not None:
                sector_perf.append((sname, to_python(mr)))
    if len(sector_perf) >= 3:
        sector_perf.sort(key=lambda x: x[1], reverse=True)
        top = sector_perf[0]
        bottom = sector_perf[-1]
        insights.append(f"Sector Leader: {top[0]} ({top[1]}% monthly)")
        insights.append(f"Sector Laggard: {bottom[0]} ({bottom[1]}% monthly)")

    # 18. Commodities
    oil = _find(market_summaries, "USO")
    if oil and "returns" in oil:
        mr = to_python(oil["returns"].get("monthly", 0) or 0)
        insights.append(f"Oil (USO): ${to_python(oil['current_price'])} ({mr}% monthly)")

    copper = _find(market_summaries, "CPER")
    if copper and "returns" in copper:
        mr = to_python(copper["returns"].get("monthly", 0) or 0)
        insights.append(f"Copper (CPER): ${to_python(copper['current_price'])} ({mr}% monthly)")

    # 19. International
    efa = _find(market_summaries, "EFA")
    eem = _find(market_summaries, "EEM")
    if efa and sp and "returns" in efa:
        efa_q = to_python(efa["returns"].get("quarterly", 0) or 0)
        spy_q = to_python(sp["returns"].get("quarterly", 0) or 0)
        gap = round(spy_q - efa_q, 2)
        insights.append(f"US vs Intl Developed: US leads by {gap}pp (quarterly)")
    if eem and sp and "returns" in eem:
        eem_q = to_python(eem["returns"].get("quarterly", 0) or 0)
        spy_q = to_python(sp["returns"].get("quarterly", 0) or 0)
        gap = round(spy_q - eem_q, 2)
        insights.append(f"US vs Emerging Markets: US leads by {gap}pp (quarterly)")

    # 20. Correlation changes
    if correlation_changes:
        sig = [p for p in correlation_changes if abs(p["correlation_change"]) >= 0.15]
        for change in sig[:3]:
            cv = change["correlation_change"]
            sign = f"+{cv}" if cv > 0 else f"{cv}"
            insights.append(f"Correlation Alert: {change['pair']} ({sign}, {change['interpretation']})")

    # 21. Crypto
    btc = _find(market_summaries, _BTC)
    eth = _find(market_summaries, _ETH)
    if btc and "returns" in btc:
        bm = to_python(btc["returns"].get("monthly", 0) or 0)
        bp = to_python(btc["current_price"])
        msg = f"BTC: ${round(bp)} ({bm}% monthly)"
        if eth and "returns" in eth:
            em = to_python(eth["returns"].get("monthly", 0) or 0)
            ep = to_python(eth["current_price"])
            msg += f", ETH: ${round(ep)} ({em}% monthly)"
        insights.append(msg)
        # BTC/ETH dominance ratio
        if eth and "returns" in eth:
            ep = to_python(eth["current_price"])
            if ep > 0:
                ratio = round(bp / ep, 1)
                insights.append(f"BTC/ETH Ratio: {ratio} (higher = BTC dominance, lower = alt strength)")

    # 22. Breakeven inflation expectations
    be5 = _macro(macro_summaries, "5Y Breakeven Inflation")
    be10 = _macro(macro_summaries, "10Y Breakeven Inflation")
    if be5 and be5.get("current_value") is not None:
        v5 = to_python(be5["current_value"])
        msg = f"5Y Breakeven Inflation: {round(v5, 2)}%, Trend: {be5['trend']}{_stale_tag(be5)}"
        if be10 and be10.get("current_value") is not None:
            v10 = to_python(be10["current_value"])
            msg += f" | 10Y: {round(v10, 2)}%, Trend: {be10['trend']}{_stale_tag(be10)}"
        insights.append(msg)

    # 23. Sahm Rule recession indicator
    sahm = _macro(macro_summaries, "Sahm Rule Recession Indicator")
    if sahm and sahm.get("current_value") is not None:
        v = to_python(sahm["current_value"])
        if v >= 0.5:
            status = "TRIGGERED (recession signal)"
        elif v >= 0.3:
            status = "Elevated (watch closely)"
        else:
            status = "Normal"
        insights.append(f"Sahm Rule: {round(v, 2)} ({status}), Trend: {sahm['trend']}{_stale_tag(sahm)}")

    # 24. Capacity utilization
    cap_util = _macro(macro_summaries, "Capacity Utilization")
    if cap_util and cap_util.get("current_value") is not None:
        v = to_python(cap_util["current_value"])
        if v > 80:
            status = "High (inflation pressure)"
        elif v < 75:
            status = "Low (economic slack)"
        else:
            status = "Normal"
        insights.append(f"Capacity Utilization: {round(v, 1)}% ({status}), Trend: {cap_util['trend']}{_stale_tag(cap_util)}")

    # 25. Nonfarm payrolls
    nfp = _macro(macro_summaries, "Nonfarm Payrolls")
    if nfp and "changes" in nfp:
        mom = nfp["changes"].get("previous_period_pct")
        if mom is not None:
            v = to_python(mom)
            insights.append(f"Nonfarm Payrolls: {round(v, 2)}% m/m change, Trend: {nfp['trend']}{_stale_tag(nfp)}")

    # 27. Mortgage rate
    mortgage = _macro(macro_summaries, "30Y Mortgage Rate")
    if mortgage and mortgage.get("current_value") is not None:
        v = to_python(mortgage["current_value"])
        if v > 7.0:
            status = "Very High (housing drag)"
        elif v > 6.0:
            status = "Elevated"
        elif v < 4.0:
            status = "Low (stimulative)"
        else:
            status = "Moderate"
        insights.append(f"30Y Mortgage Rate: {round(v, 2)}% ({status}), Trend: {mortgage['trend']}{_stale_tag(mortgage)}")

    # 28. Personal saving rate
    saving = _macro(macro_summaries, "Personal Saving Rate")
    if saving and saving.get("current_value") is not None:
        v = to_python(saving["current_value"])
        if v < 3.0:
            status = "Low (consumer fragility)"
        elif v > 10.0:
            status = "High (precautionary saving)"
        else:
            status = "Normal"
        insights.append(f"Personal Saving Rate: {round(v, 1)}% ({status}), Trend: {saving['trend']}{_stale_tag(saving)}")

    # 29. 1Y Inflation Expectations (UMich)
    mich = _macro(macro_summaries, "1Y Inflation Expectations (UMich)")
    if mich and mich.get("current_value") is not None:
        v = to_python(mich["current_value"])
        insights.append(f"1Y Inflation Expectations (UMich): {round(v, 1)}%, Trend: {mich['trend']}{_stale_tag(mich)}")

    # 30. Trade-Weighted Dollar
    twdi = _macro(macro_summaries, "Trade-Weighted Dollar Index")
    if twdi and twdi.get("current_value") is not None:
        v = to_python(twdi["current_value"])
        insights.append(f"Trade-Weighted Dollar: {round(v, 2)}, Trend: {twdi['trend']}{_stale_tag(twdi)}")

    # --- New data source insights ---

    # COT positioning insights
    if cot_data:
        insights.extend(_generate_cot_insights(cot_data))

    # Crypto sentiment insights
    if crypto_sentiment:
        insights.extend(_generate_crypto_sentiment_insights(crypto_sentiment))

    # Valuation insights
    if valuations:
        insights.extend(_generate_valuation_insights(valuations, macro_summaries))

    # Crypto derivatives insights
    if crypto_derivatives:
        insights.extend(_generate_crypto_derivatives_insights(crypto_derivatives))

    # Build report
    momentum_ranking = _build_momentum_ranking(market_summaries)
    breadth_data = _build_breadth(market_summaries)

    report = {
        "report_date": report_date,
        "summary": "Daily Financial Market Report",
        "key_insights": insights,
        "momentum_ranking": momentum_ranking,
        "breadth": breadth_data,
        "macro_data": macro_summaries,
        "market_data": market_summaries,
        "correlations": correlation_matrix.infer_objects(copy=False).fillna(0).to_dict(),
        "correlation_changes": correlation_changes,
    }

    # Add new data sections (only if data exists)
    if cot_data:
        report["cot_positioning"] = cot_data
    if crypto_sentiment:
        report["crypto_sentiment"] = crypto_sentiment
    if valuations:
        report["valuations"] = valuations
    if crypto_derivatives:
        report["crypto_derivatives"] = crypto_derivatives

    return report
