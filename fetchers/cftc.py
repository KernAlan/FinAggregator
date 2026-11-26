import csv
import io
import json
import logging
import os
import zipfile
from datetime import datetime, timedelta

import requests

from config.assets import COT_CONTRACTS
from config.settings import TIINGO_CACHE_DIR

logger = logging.getLogger("finance_agent")

_CACHE_TTL_DAYS = 7  # weekly data, cache for 7 days

_FINANCIAL_URL = "https://www.cftc.gov/files/dea/history/fut_fin_txt_{year}.zip"
_DISAGG_URL = "https://www.cftc.gov/files/dea/history/fut_disagg_txt_{year}.zip"

# Column mappings for each report type
_FINANCIAL_COLS = {
    "date_col": "Report_Date_as_YYYY-MM-DD",
    "code_col": "CFTC_Contract_Market_Code",
    "long_col": "Lev_Money_Positions_Long_All",
    "short_col": "Lev_Money_Positions_Short_All",
}
_DISAGG_COLS = {
    "date_col": "Report_Date_as_YYYY-MM-DD",
    "code_col": "CFTC_Contract_Market_Code",
    "long_col": "M_Money_Positions_Long_All",
    "short_col": "M_Money_Positions_Short_All",
}


def _cache_path(report_type: str, year: int) -> str:
    os.makedirs(TIINGO_CACHE_DIR, exist_ok=True)
    return os.path.join(TIINGO_CACHE_DIR, f"cftc_{report_type}_{year}.json")


def _read_cache(path: str) -> list[dict] | None:
    if not os.path.exists(path):
        return None
    try:
        mtime = datetime.fromtimestamp(os.path.getmtime(path))
        if datetime.now() - mtime > timedelta(days=_CACHE_TTL_DAYS):
            return None
        with open(path, "r") as f:
            return json.load(f)
    except Exception:
        return None


def _write_cache(path: str, data: list[dict]):
    try:
        with open(path, "w") as f:
            json.dump(data, f)
    except Exception as exc:
        logger.warning("Failed to write CFTC cache %s: %s", path, exc)


def _download_and_parse(url: str, cols: dict) -> list[dict]:
    """Download CFTC zip, extract CSV, return list of row dicts."""
    try:
        resp = requests.get(url, timeout=60)
        if resp.status_code != 200:
            logger.warning("CFTC download failed: HTTP %d for %s", resp.status_code, url)
            return []
        zf = zipfile.ZipFile(io.BytesIO(resp.content))
        csv_name = zf.namelist()[0]
        with zf.open(csv_name) as f:
            text = io.TextIOWrapper(f, encoding="utf-8", errors="replace")
            reader = csv.DictReader(text)
            rows = []
            for row in reader:
                rows.append({
                    "date": row.get(cols["date_col"], "").strip(),
                    "code": row.get(cols["code_col"], "").strip(),
                    "long": row.get(cols["long_col"], "").strip(),
                    "short": row.get(cols["short_col"], "").strip(),
                })
            return rows
    except Exception as exc:
        logger.error("CFTC parse error for %s: %s", url, exc)
        return []


def _get_report_data(report_type: str) -> list[dict]:
    """Get parsed rows for a report type, using cache when possible."""
    now = datetime.now()
    current_year = now.year

    # Try cache for current year first
    cache = _cache_path(report_type, current_year)
    cached = _read_cache(cache)
    if cached is not None:
        return cached

    # Download current year + previous year for 3-year history
    all_rows = []
    for year in range(current_year - 3, current_year + 1):
        if report_type == "financial":
            url = _FINANCIAL_URL.format(year=year)
            cols = _FINANCIAL_COLS
        else:
            url = _DISAGG_URL.format(year=year)
            cols = _DISAGG_COLS
        logger.info("Downloading CFTC %s data for %d ...", report_type, year)
        rows = _download_and_parse(url, cols)
        all_rows.extend(rows)

    if all_rows:
        _write_cache(cache, all_rows)
    return all_rows


def _compute_percentile(values: list[float], current: float) -> float:
    """Percentile rank of current value within historical values."""
    if not values:
        return 50.0
    below = sum(1 for v in values if v < current)
    return round(below / len(values) * 100, 1)


def fetch_cot_positioning() -> list[dict]:
    """Fetch and process CFTC COT data for configured contracts.

    Returns a list of dicts with net position, percentile, and signal
    for each contract.
    """
    # Load both report types
    financial_rows = _get_report_data("financial")
    disagg_rows = _get_report_data("disaggregated")

    report_data = {
        "financial": financial_rows,
        "disaggregated": disagg_rows,
    }

    results = []
    for name, meta in COT_CONTRACTS.items():
        code = meta["code"]
        report_type = meta["report"]
        rows = report_data.get(report_type, [])

        # Filter by contract code
        contract_rows = [r for r in rows if r["code"] == code]
        if not contract_rows:
            logger.warning("No COT data found for %s (code %s)", name, code)
            continue

        # Parse and sort by date
        parsed = []
        for r in contract_rows:
            try:
                long_pos = int(r["long"].replace(",", "")) if r["long"] else 0
                short_pos = int(r["short"].replace(",", "")) if r["short"] else 0
                net = long_pos - short_pos
                parsed.append({"date": r["date"], "net": net})
            except (ValueError, TypeError):
                continue

        if not parsed:
            logger.warning("No parseable COT rows for %s", name)
            continue

        parsed.sort(key=lambda x: x["date"])
        current_net = parsed[-1]["net"]
        current_date = parsed[-1]["date"]
        all_nets = [p["net"] for p in parsed]

        percentile = _compute_percentile(all_nets[:-1] if len(all_nets) > 1 else all_nets, current_net)

        if percentile >= 90:
            signal = "Crowded Long"
        elif percentile <= 10:
            signal = "Crowded Short"
        elif percentile >= 75:
            signal = "Elevated Long"
        elif percentile <= 25:
            signal = "Elevated Short"
        else:
            signal = "Neutral"

        results.append({
            "contract": name,
            "category": meta["category"],
            "date": current_date,
            "net_position": current_net,
            "percentile": percentile,
            "signal": signal,
        })

    return results
