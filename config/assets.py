MACRO_INDICATORS = {
    # Economic Growth
    "GDP": {"series_id": "GDP", "frequency": "quarterly"},
    "Real GDP": {"series_id": "GDPC1", "frequency": "quarterly"},
    "GDP Growth Rate": {"series_id": "A191RL1Q225SBEA", "frequency": "quarterly"},
    # Employment
    "Unemployment Rate": {"series_id": "UNRATE", "frequency": "monthly"},
    "Initial Jobless Claims": {"series_id": "ICSA", "frequency": "weekly"},
    "Employment Population Ratio": {"series_id": "EMRATIO", "frequency": "monthly"},
    # Inflation
    "Consumer Price Index (CPI)": {"series_id": "CPIAUCSL", "frequency": "monthly"},
    "Core CPI": {"series_id": "CPILFESL", "frequency": "monthly"},
    "Producer Price Index (PPI)": {"series_id": "PPIACO", "frequency": "monthly"},
    "PCE Price Index": {"series_id": "PCEPILFE", "frequency": "monthly"},
    # Monetary Policy
    "Federal Funds Rate": {"series_id": "FEDFUNDS", "frequency": "monthly"},
    "Money Supply M2": {"series_id": "M2SL", "frequency": "monthly"},
    "10-Year Treasury Rate": {"series_id": "GS10", "frequency": "monthly"},
    "2-Year Treasury Rate": {"series_id": "GS2", "frequency": "monthly"},
    "Treasury Yield Curve": {"series_id": "T10Y2Y", "frequency": "daily"},
    # Credit Spreads
    "Baa Corporate Bond Yield": {"series_id": "BAA", "frequency": "monthly"},
    "Aaa Corporate Bond Yield": {"series_id": "AAA", "frequency": "monthly"},
    "Corporate Bond Spread": {"series_id": "BAA10Y", "frequency": "daily"},
    "High Yield Spread": {"series_id": "BAAFFM", "frequency": "monthly"},
    # Fed Balance Sheet / Liquidity Plumbing
    "Fed Total Assets": {"series_id": "WALCL", "frequency": "weekly"},
    "Reverse Repo Facility": {"series_id": "RRPONTSYD", "frequency": "daily"},
    "Treasury General Account": {"series_id": "WTREGEN", "frequency": "weekly"},
    # Liquidity Measures
    "Commercial Bank Assets": {"series_id": "TLAACBW027SBOG", "frequency": "weekly"},
    "Commercial Paper Outstanding": {"series_id": "COMPOUT", "frequency": "weekly"},
    "Bank Credit": {"series_id": "TOTBKCR", "frequency": "weekly"},
    # Leading Indicators
    "Building Permits": {"series_id": "PERMIT", "frequency": "monthly"},
    "Housing Starts": {"series_id": "HOUST", "frequency": "monthly"},
    "Manufacturers New Orders": {"series_id": "NEWORDER", "frequency": "monthly"},
    # Key Indicators
    "Consumer Sentiment": {"series_id": "UMCSENT", "frequency": "monthly"},
    "Retail Sales": {"series_id": "RSAFS", "frequency": "monthly"},
    "Industrial Production": {"series_id": "INDPRO", "frequency": "monthly"},
    "Average Hourly Earnings": {"series_id": "CES0500000003", "frequency": "monthly"},
    "Average Hourly Earnings YoY": {"series_id": "AHETPI", "frequency": "monthly"},
    # Employment proxies (NOT the actual ISM PMI surveys)
    "Manufacturing Employment": {"series_id": "MANEMP", "frequency": "monthly"},
    "Services Production Index": {"series_id": "SRVPRD", "frequency": "monthly"},
    # Volatility (actual VIX level from CBOE via FRED)
    "VIX": {"series_id": "VIXCLS", "frequency": "daily"},
    # Financial Conditions Indices
    "Financial Conditions (NFCI)": {"series_id": "NFCI", "frequency": "weekly"},
    "Adjusted Financial Conditions (ANFCI)": {"series_id": "ANFCI", "frequency": "weekly"},
    # Inflation Expectations & Real Yields
    "5Y Breakeven Inflation": {"series_id": "T5YIE", "frequency": "daily"},
    "10Y Breakeven Inflation": {"series_id": "T10YIE", "frequency": "daily"},
    "5Y Real Yield": {"series_id": "DFII5", "frequency": "daily"},
    "10Y Real Yield": {"series_id": "DFII10", "frequency": "daily"},
    # Recession / Cycle
    "Sahm Rule Recession Indicator": {"series_id": "SAHMREALTIME", "frequency": "monthly"},
    "Capacity Utilization": {"series_id": "TCU", "frequency": "monthly"},
    # Housing & Consumer
    "Case-Shiller Home Price Index": {"series_id": "CSUSHPINSA", "frequency": "monthly"},
    "Personal Saving Rate": {"series_id": "PSAVERT", "frequency": "monthly"},
    "30Y Mortgage Rate": {"series_id": "MORTGAGE30US", "frequency": "weekly"},
    # Employment
    "Nonfarm Payrolls": {"series_id": "PAYEMS", "frequency": "monthly"},
    # Credit & Leverage
    "Consumer Credit": {"series_id": "TOTALSL", "frequency": "monthly"},
    "Margin Debt": {"series_id": "BOGZ1FL663067003Q", "frequency": "quarterly"},
    # Sentiment & FX
    "1Y Inflation Expectations (UMich)": {"series_id": "MICH", "frequency": "monthly"},
    "Trade-Weighted Dollar Index": {"series_id": "DTWEXBGS", "frequency": "daily"},
}

# Full mode: ETF proxies for indices, direct tickers for stocks/ETFs
KEY_ASSETS = {
    # Major Indices (ETF proxies — Tiingo has no direct index support)
    "S&P 500": "SPY",
    "Dow Jones": "DIA",
    "NASDAQ": "QQQ",
    "Russell 2000": "IWM",
    # Sector ETFs (for rotation analysis)
    "Technology Sector": "XLK",
    "Financials": "XLF",
    "Energy": "XLE",
    "Healthcare": "XLV",
    "Consumer Discretionary": "XLY",
    "Consumer Staples": "XLP",
    "Utilities": "XLU",
    # Thematic Tech
    "Semiconductor ETF": "SMH",
    "Software ETF": "IGV",
    "AI & Robotics ETF": "BOTZ",
    # MAG 7 Stocks
    "Apple": "AAPL",
    "Microsoft": "MSFT",
    "Alphabet": "GOOGL",
    "Amazon": "AMZN",
    "Meta": "META",
    "Tesla": "TSLA",
    "NVIDIA": "NVDA",
    # Other AI Players
    "AMD": "AMD",
    "Palantir": "PLTR",
    "C3.ai": "AI",
    "Super Micro": "SMCI",
    # Commodities
    "Oil": "USO",
    "Copper": "CPER",
    # International
    "Intl Developed": "EFA",
    "Emerging Markets": "EEM",
    # Crypto (routed to Tiingo crypto endpoint)
    "Bitcoin": "btcusd",
    "Ethereum": "ethusd",
}

# Minimal mode assets (8 tickers)
MINIMAL_ASSETS = {
    "S&P 500 ETF": "SPY",
    "Nasdaq 100 ETF": "QQQ",
    "Russell 2000 ETF": "IWM",
    "US Core Bonds": "BND",
    "High Yield Credit": "HYG",
    "US Dollar Index": "UUP",
    "Gold": "GLD",
    "Bitcoin": "btcusd",
}

# Tickers that use the Tiingo crypto endpoint
CRYPTO_TICKERS = {"btcusd", "ethusd"}

LOOKBACK_PERIODS = {
    "daily": 1,
    "weekly": 7,
    "monthly": 30,
    "quarterly": 90,
    "yearly": 365,
}

# Key pairs for correlation change tracking
# Tickers for Financial Modeling Prep valuation data
FMP_TICKERS_MINIMAL = ["SPY"]
FMP_TICKERS_FULL = ["SPY", "AAPL", "MSFT", "GOOGL", "AMZN", "META", "TSLA", "NVDA"]

# CFTC Commitment of Traders contracts to track
COT_CONTRACTS = {
    "S&P 500 E-mini": {"code": "13874A", "report": "financial", "category": "Leveraged Funds"},
    "10Y Treasury": {"code": "043602", "report": "financial", "category": "Leveraged Funds"},
    "Gold (COMEX)": {"code": "088691", "report": "disaggregated", "category": "Managed Money"},
    "WTI Crude Oil": {"code": "067651", "report": "disaggregated", "category": "Managed Money"},
    "Bitcoin (CME)": {"code": "133741", "report": "financial", "category": "Leveraged Funds"},
}

CORRELATION_PAIRS = [
    # Broad equity relationships
    ("SPY", "btcusd"),
    ("SPY", "IWM"),
    ("SPY", "QQQ"),
    ("SPY", "BND"),
    ("SPY", "GLD"),
    # Commodities vs equity
    ("SPY", "USO"),
    ("SPY", "CPER"),
    # International vs US
    ("SPY", "EFA"),
    ("SPY", "EEM"),
    # Tech vs broad market
    ("XLK", "SPY"),
    ("SMH", "SPY"),
    # Growth vs value / defensive
    ("XLK", "DIA"),
    ("XLY", "XLP"),
    # Sector rotation signals
    ("XLF", "SPY"),
    ("XLE", "SPY"),
    ("XLU", "SPY"),
    # Credit & risk
    ("HYG", "SPY"),
    ("UUP", "SPY"),
    # Tech leadership
    ("AAPL", "XLK"),
    ("NVDA", "SMH"),
    ("NVDA", "btcusd"),
]
