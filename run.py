import datetime
import json
import os

from config.settings import (
    COINALYZE_API_KEY,
    DATA_DIR,
    END_DATE,
    FMP_API_KEY,
    MINIMAL_MODE,
    QUANT_DUMP_ENABLE,
    QUANT_INCLUDE_MACRO_HISTORY,
    QUANT_INCLUDE_PRICE_HISTORY,
    QUANT_INCLUDE_YF_OPTIONS,
    QUANT_OPTIONS_EXPIRIES_LIMIT,
    QUANT_OPTIONS_TICKERS,
    QUANT_STRICT_QA,
    START_DATE,
)
from config.assets import (
    FMP_TICKERS_FULL,
    FMP_TICKERS_MINIMAL,
    KEY_ASSETS,
    LOOKBACK_PERIODS,
    MACRO_INDICATORS,
    MINIMAL_ASSETS,
)
from fetchers.fred import get_all_macro_data_with_series
from fetchers.tiingo import get_bulk_data
from fetchers.cftc import fetch_cot_positioning
from fetchers.crypto_sentiment import fetch_crypto_sentiment
from fetchers.fmp import fetch_valuations
from fetchers.coinalyze import fetch_crypto_derivatives
from fetchers.yfinance_quant import fetch_yfinance_quant_data
from processors.correlations import calculate_correlations
from processors.insights import generate_market_insights
from processors.pivot_signals import compute_pivot_signals
from processors.ratios import calculate_intermarket_ratios
from processors.quant_dataset import build_quant_research_dataset
from processors.report_delta import compute_report_delta
from processors.technical import create_market_summary
from utils.logging import setup_logging
from utils.serialization import CustomJSONEncoder


def main():
    logger = setup_logging()

    os.makedirs(DATA_DIR, exist_ok=True)

    # 1. Macro data from FRED
    logger.info("=== Retrieving and Summarizing Macroeconomic Indicators ===")
    macro_summaries, macro_histories = get_all_macro_data_with_series(
        MACRO_INDICATORS, START_DATE, END_DATE
    )

    # 2. Market data from Tiingo
    logger.info("=== Retrieving and Summarizing Market Data ===")

    if MINIMAL_MODE:
        logger.info("Minimal mode enabled (%d tickers)", len(MINIMAL_ASSETS))
        assets_map = MINIMAL_ASSETS
    else:
        assets_map = KEY_ASSETS

    tickers = list(assets_map.values())
    assets_data = get_bulk_data(tickers, START_DATE, END_DATE)

    market_summaries = []
    for name, ticker in assets_map.items():
        data = assets_data.get(ticker)
        if data is not None and not data.empty:
            logger.info("Processing %s (%s) — %d data points", name, ticker, len(data))
            summary = create_market_summary(data, name, ticker, LOOKBACK_PERIODS)
            if summary:
                market_summaries.append(summary)
        else:
            logger.warning("No data returned for %s (%s)", name, ticker)

    # 3. Correlations
    logger.info("=== Calculating Asset Correlations ===")
    correlation_data = calculate_correlations(assets_data)

    # 4. CFTC Commitment of Traders data
    logger.info("=== Fetching CFTC COT Positioning Data ===")
    cot_data = None
    try:
        cot_data = fetch_cot_positioning()
        if cot_data:
            logger.info("COT data: %d contracts processed", len(cot_data))
        else:
            logger.warning("No COT data returned")
    except Exception as exc:
        logger.error("Error fetching COT data: %s", exc)

    # 5. Crypto sentiment (CoinGecko + Fear & Greed — no API key needed)
    logger.info("=== Fetching Crypto Sentiment Data ===")
    crypto_sentiment = None
    try:
        crypto_sentiment = fetch_crypto_sentiment()
        if crypto_sentiment:
            logger.info("Crypto sentiment data retrieved")
        else:
            logger.warning("No crypto sentiment data returned")
    except Exception as exc:
        logger.error("Error fetching crypto sentiment: %s", exc)

    # 6. FMP valuation data (optional — requires API key)
    valuations = None
    if FMP_API_KEY:
        logger.info("=== Fetching FMP Valuation Data ===")
        try:
            fmp_tickers = FMP_TICKERS_MINIMAL if MINIMAL_MODE else FMP_TICKERS_FULL
            valuations = fetch_valuations(fmp_tickers)
            if valuations:
                logger.info("FMP data: %d tickers processed", len(valuations))
            else:
                logger.warning("No FMP data returned")
        except Exception as exc:
            logger.error("Error fetching FMP data: %s", exc)
    else:
        logger.info("FMP_API_KEY not set, skipping valuation data")

    # 7. Crypto derivatives (optional — requires API key)
    crypto_derivatives = None
    if COINALYZE_API_KEY:
        logger.info("=== Fetching Crypto Derivatives Data ===")
        try:
            crypto_derivatives = fetch_crypto_derivatives()
            if crypto_derivatives:
                logger.info("Crypto derivatives data: %d assets", len(crypto_derivatives))
            else:
                logger.warning("No crypto derivatives data returned")
        except Exception as exc:
            logger.error("Error fetching crypto derivatives: %s", exc)
    else:
        logger.info("COINALYZE_API_KEY not set, skipping crypto derivatives")

    # 7b. Optional yfinance quant payload (options/fundamentals)
    yfinance_quant_data = None
    if QUANT_INCLUDE_YF_OPTIONS:
        logger.info("=== Fetching yfinance Quant Metadata (options/fundamentals) ===")
        try:
            yf_tickers = sorted(
                {
                    t.upper()
                    for t in list(assets_map.values()) + QUANT_OPTIONS_TICKERS
                    if t and t.isalpha() and t.lower() != t
                }
            )
            yfinance_quant_data = fetch_yfinance_quant_data(
                yf_tickers,
                options_expiries_limit=QUANT_OPTIONS_EXPIRIES_LIMIT,
            )
            logger.info("yfinance quant payload: %d tickers", len(yfinance_quant_data or {}))
        except Exception as exc:
            logger.error("Error fetching yfinance quant metadata: %s", exc)

    # 8. Insights & report
    logger.info("=== Generating Daily Market Report ===")
    report = generate_market_insights(
        macro_summaries,
        market_summaries,
        correlation_data,
        cot_data=cot_data,
        crypto_sentiment=crypto_sentiment,
        valuations=valuations,
        crypto_derivatives=crypto_derivatives,
    )

    # 9. Pivot signals (minimal mode)
    if MINIMAL_MODE:
        try:
            report["pivot_signals"] = compute_pivot_signals(assets_data)
        except Exception as exc:
            logger.error("Error computing pivot signals: %s", exc)

    # 10. Intermarket ratios
    logger.info("=== Computing Intermarket Ratios ===")
    try:
        ratios, ratio_insights = calculate_intermarket_ratios(
            assets_data, minimal_mode=MINIMAL_MODE
        )
        if ratios:
            report["intermarket_ratios"] = ratios
            if ratio_insights:
                report["key_insights"].extend(ratio_insights)
            logger.info("Intermarket ratios: %d computed", len(ratios))
        else:
            logger.warning("No intermarket ratios computed")
    except Exception as exc:
        logger.error("Error computing intermarket ratios: %s", exc)

    # 11. Report delta (compare against previous report)
    logger.info("=== Computing Report Delta ===")
    try:
        delta = compute_report_delta(report, DATA_DIR)
        if delta:
            report["report_delta"] = delta
            sig_count = delta.get("total_significant_changes", 0)
            if sig_count > 0:
                report["key_insights"].insert(
                    0,
                    f"Delta vs {delta['previous_report_date']}: "
                    f"{sig_count} significant change(s) detected"
                )
            logger.info("Report delta computed: %d significant changes", sig_count)
        else:
            logger.info("No previous report for delta comparison")
    except Exception as exc:
        logger.error("Error computing report delta: %s", exc)

    # 11b. Quant research dataset (big JSON payload)
    if QUANT_DUMP_ENABLE:
        logger.info("=== Building Quant Research Dataset ===")
        try:
            quant_dataset = build_quant_research_dataset(
                assets_map=assets_map,
                assets_data=assets_data,
                macro_summaries=macro_summaries,
                macro_histories=macro_histories,
                yfinance_quant_data=yfinance_quant_data,
                include_price_history=QUANT_INCLUDE_PRICE_HISTORY,
                include_macro_history=QUANT_INCLUDE_MACRO_HISTORY,
            )
            report["quant_research_dataset"] = quant_dataset
            qa_issue_count = (
                quant_dataset.get("data_quality", {}).get("issue_count", 0)
                if isinstance(quant_dataset, dict)
                else 0
            )
            if QUANT_STRICT_QA and qa_issue_count > 0:
                raise RuntimeError(
                    f"Quant strict QA failed: {qa_issue_count} asset(s) have data-quality issues"
                )
        except Exception as exc:
            logger.error("Error building quant research dataset: %s", exc)

    # 12. Write JSON
    report_path = os.path.join(
        DATA_DIR,
        f"daily_market_report_{datetime.datetime.today().strftime('%Y-%m-%d')}.json",
    )
    with open(report_path, "w") as f:
        json.dump(report, f, indent=2, cls=CustomJSONEncoder)

    logger.info("Daily report saved to %s", report_path)


if __name__ == "__main__":
    main()
