import os
import datetime
from dotenv import load_dotenv

load_dotenv()

# --- Required API keys ---
FRED_API_KEY = os.getenv("FRED_API_KEY")
if not FRED_API_KEY:
    raise ValueError("FRED_API_KEY not found in environment variables. Please check your .env file.")

TIINGO_API_KEY = os.getenv("TIINGO_API_KEY")
if not TIINGO_API_KEY:
    raise ValueError("TIINGO_API_KEY not found in environment variables. Please check your .env file.")

# --- Optional API keys (features gracefully skip if not set) ---
FMP_API_KEY = os.getenv("FMP_API_KEY")
COINALYZE_API_KEY = os.getenv("COINALYZE_API_KEY")

# --- Mode ---
MINIMAL_MODE = os.getenv("MINIMAL_MODE", "1").strip() not in ("0", "false", "False")

# --- Date range (5 years of historical data) ---
END_DATE = datetime.datetime.today().strftime("%Y-%m-%d")
START_DATE = (datetime.datetime.today() - datetime.timedelta(days=5 * 365)).strftime("%Y-%m-%d")

# --- Tiingo settings ---
TIINGO_SLEEP_SECONDS = float(os.getenv("TIINGO_SLEEP_SECONDS", "0.2"))
TIINGO_CACHE_DIR = os.getenv("TIINGO_CACHE_DIR", "cache")
TIINGO_CACHE_TTL_HOURS = float(os.getenv("TIINGO_CACHE_TTL_HOURS", "12"))

# --- Output ---
DATA_DIR = "data"

# --- Quant dataset output ---
QUANT_DUMP_ENABLE = os.getenv("QUANT_DUMP_ENABLE", "1").strip() not in ("0", "false", "False")
QUANT_INCLUDE_PRICE_HISTORY = os.getenv("QUANT_INCLUDE_PRICE_HISTORY", "1").strip() not in ("0", "false", "False")
QUANT_INCLUDE_MACRO_HISTORY = os.getenv("QUANT_INCLUDE_MACRO_HISTORY", "1").strip() not in ("0", "false", "False")
QUANT_INCLUDE_YF_OPTIONS = os.getenv("QUANT_INCLUDE_YF_OPTIONS", "1").strip() not in ("0", "false", "False")
QUANT_OPTIONS_EXPIRIES_LIMIT = int(os.getenv("QUANT_OPTIONS_EXPIRIES_LIMIT", "3"))
QUANT_STRICT_QA = os.getenv("QUANT_STRICT_QA", "0").strip() not in ("0", "false", "False")
QUANT_OPTIONS_TICKERS = [
    t.strip().upper()
    for t in os.getenv("QUANT_OPTIONS_TICKERS", "SPY,QQQ,IWM,AAPL,MSFT,NVDA,TSLA,AMZN,META,GOOGL").split(",")
    if t.strip()
]
