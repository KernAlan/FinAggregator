import argparse
import csv
import json
import math
import os
from datetime import datetime

try:
    import yfinance as yf
except ImportError:  # pragma: no cover - handled at runtime
    yf = None


DEFAULT_CONFIG_PATH = os.path.join("config", "ai_hardware_scenarios.json")
DEFAULT_OUTPUT_DIR = "data"


def _money(value):
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    sign = "-" if value < 0 else ""
    value = abs(value)
    if value >= 1e12:
        return f"{sign}${value / 1e12:.2f}T"
    if value >= 1e9:
        return f"{sign}${value / 1e9:.1f}B"
    if value >= 1e6:
        return f"{sign}${value / 1e6:.1f}M"
    return f"{sign}${value:,.0f}"


def _units(value):
    if value >= 1e6:
        return f"{value / 1e6:.2f}M"
    if value >= 1e3:
        return f"{value / 1e3:.1f}K"
    return f"{value:,.0f}"


def _pct(value):
    if value is None:
        return ""
    return f"{value * 100:.1f}%"


def load_config(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def fetch_market_caps(tickers, overrides, use_live=True):
    caps = {ticker: overrides[ticker] for ticker in overrides if overrides[ticker]}
    missing = [ticker for ticker in tickers if ticker not in caps]
    if not use_live or not missing or yf is None:
        return caps

    for ticker in missing:
        try:
            info = yf.Ticker(ticker).fast_info
            cap = getattr(info, "market_cap", None)
            if cap:
                caps[ticker] = float(cap)
        except Exception:
            continue
    return caps


def add_revenue(company_rows, ticker, segment, revenue, operating_margin, units=None):
    row = company_rows.setdefault(
        ticker,
        {
            "ticker": ticker,
            "scenario_revenue_usd": 0.0,
            "scenario_operating_income_usd": 0.0,
            "accelerator_units": 0.0,
            "host_cpu_units": 0.0,
            "storage_tb": 0.0,
            "segments": {},
        },
    )
    row["scenario_revenue_usd"] += revenue
    row["scenario_operating_income_usd"] += revenue * operating_margin
    row["segments"][segment] = row["segments"].get(segment, 0.0) + revenue
    if segment == "accelerator":
        row["accelerator_units"] += units or 0.0
    elif segment == "host_cpu":
        row["host_cpu_units"] += units or 0.0
    elif segment == "storage":
        row["storage_tb"] += units or 0.0


def simulate_scenario(config, scenario_name, market_caps):
    scenario = config["scenarios"][scenario_name]
    companies = config["companies"]
    tax_rate = config["tax_rate"]
    target_pe = config["target_pe"]
    model_year = config["model_year"]
    company_rows = {}

    accelerator_spend = scenario["annual_ai_accelerator_spend_usd"]
    accelerator_asp = scenario["accelerator_asp_usd"]
    total_accelerator_units = accelerator_spend / accelerator_asp

    for ticker, share in scenario["accelerator_supplier_share"].items():
        if ticker == "other":
            continue
        revenue = accelerator_spend * share
        units = total_accelerator_units * share
        margin = scenario["segment_operating_margin"]["accelerator"].get(ticker, 0.0)
        add_revenue(company_rows, ticker, "accelerator", revenue, margin, units)

    total_cpu_units = total_accelerator_units * scenario["host_cpu_per_accelerator"]
    total_cpu_spend = total_cpu_units * scenario["host_cpu_asp_usd"]
    for ticker, share in scenario["host_cpu_supplier_share"].items():
        revenue = total_cpu_spend * share
        units = total_cpu_units * share
        margin = scenario["segment_operating_margin"]["host_cpu"].get(ticker, 0.0)
        add_revenue(company_rows, ticker, "host_cpu", revenue, margin, units)

    total_storage_tb = total_accelerator_units * scenario["storage_tb_per_accelerator"]
    total_storage_spend = total_storage_tb * scenario["storage_asp_per_tb_usd"]
    for ticker, share in scenario["storage_supplier_share"].items():
        if ticker == "other":
            continue
        revenue = total_storage_spend * share
        tb = total_storage_tb * share
        margin = scenario["segment_operating_margin"]["storage"].get(ticker, 0.0)
        add_revenue(company_rows, ticker, "storage", revenue, margin, tb)

    rows = []
    years_forward = max(model_year - datetime.today().year, 1)
    for ticker, row in company_rows.items():
        company = companies.get(ticker, {})
        baseline_revenue = company.get("baseline_revenue_usd", 0.0)
        baseline_net_income = company.get("baseline_net_income_usd", 0.0)
        baseline_growth = company.get("baseline_growth_without_ai_upside", 0.0)
        baseline_future_net_income = baseline_net_income * ((1 + baseline_growth) ** years_forward)
        normalized_baseline_net_income = max(baseline_future_net_income, 0.0)
        scenario_net_income = row["scenario_operating_income_usd"] * (1 - tax_rate)
        total_net_income = normalized_baseline_net_income + scenario_net_income
        implied_value = total_net_income * company.get("scenario_revenue_multiple", target_pe)
        market_cap = market_caps.get(ticker)
        incremental_net_income_needed = None
        revenue_needed_at_scenario_margin = None
        market_cap_gap = None

        if market_cap:
            market_cap_gap = implied_value / market_cap - 1
            target_net_income = market_cap / target_pe
            incremental_net_income_needed = max(target_net_income - normalized_baseline_net_income, 0.0)
            blended_margin = (
                row["scenario_operating_income_usd"] / row["scenario_revenue_usd"]
                if row["scenario_revenue_usd"]
                else 0.0
            )
            if blended_margin:
                revenue_needed_at_scenario_margin = incremental_net_income_needed / (
                    blended_margin * (1 - tax_rate)
                )

        rows.append(
            {
                "scenario": scenario_name,
                "ticker": ticker,
                "company": company.get("name", ticker),
                "market_cap_usd": market_cap,
                "baseline_revenue_usd": baseline_revenue,
                "baseline_future_net_income_usd": baseline_future_net_income,
                "normalized_baseline_net_income_usd": normalized_baseline_net_income,
                "scenario_revenue_usd": row["scenario_revenue_usd"],
                "scenario_revenue_vs_baseline": (
                    row["scenario_revenue_usd"] / baseline_revenue if baseline_revenue else None
                ),
                "scenario_net_income_usd": scenario_net_income,
                "total_modeled_net_income_usd": total_net_income,
                "implied_value_usd": implied_value,
                "implied_value_vs_market_cap": market_cap_gap,
                "incremental_net_income_needed_to_support_market_cap_usd": incremental_net_income_needed,
                "scenario_revenue_needed_to_support_market_cap_usd": revenue_needed_at_scenario_margin,
                "accelerator_units": row["accelerator_units"],
                "host_cpu_units": row["host_cpu_units"],
                "storage_tb": row["storage_tb"],
                "segment_revenue_json": json.dumps(row["segments"], sort_keys=True),
            }
        )

    return {
        "scenario": scenario_name,
        "description": scenario["description"],
        "model_year": model_year,
        "annual_ai_accelerator_spend_usd": accelerator_spend,
        "accelerator_asp_usd": accelerator_asp,
        "total_accelerator_units": total_accelerator_units,
        "total_host_cpu_units": total_cpu_units,
        "total_storage_tb": total_storage_tb,
        "rows": rows,
    }


def write_csv(path, rows):
    if not rows:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def print_summary(results):
    for result in results:
        print()
        print(f"Scenario: {result['scenario']} ({result['model_year']})")
        print(result["description"])
        print(
            "AI accelerator spend: "
            f"{_money(result['annual_ai_accelerator_spend_usd'])}; "
            f"accelerators: {_units(result['total_accelerator_units'])}; "
            f"host CPUs: {_units(result['total_host_cpu_units'])}; "
            f"storage: {_units(result['total_storage_tb'])} TB"
        )
        print(
            f"{'Ticker':<6} {'Scenario Rev':>14} {'Rev/Base':>10} "
            f"{'AI Net Inc':>12} {'Mkt Cap':>12} {'Implied Value':>15} {'Vs Mkt Cap':>11} "
            f"{'Acc Units':>11} {'CPU Units':>10}"
        )
        for row in sorted(result["rows"], key=lambda r: r["scenario_revenue_usd"], reverse=True):
            print(
                f"{row['ticker']:<6} "
                f"{_money(row['scenario_revenue_usd']):>14} "
                f"{_pct(row['scenario_revenue_vs_baseline']):>10} "
                f"{_money(row['scenario_net_income_usd']):>12} "
                f"{_money(row['market_cap_usd']):>12} "
                f"{_money(row['implied_value_usd']):>15} "
                f"{_pct(row['implied_value_vs_market_cap']):>11} "
                f"{_units(row['accelerator_units']):>11} "
                f"{_units(row['host_cpu_units']):>10}"
            )


def main():
    parser = argparse.ArgumentParser(
        description="Simulate AI hardware bull scenarios and compare them with market pricing."
    )
    parser.add_argument("--config", default=DEFAULT_CONFIG_PATH)
    parser.add_argument(
        "--scenario",
        action="append",
        help="Scenario name to run. Repeat for multiple. Defaults to all scenarios.",
    )
    parser.add_argument("--output-dir", default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--no-live-market-caps", action="store_true")
    args = parser.parse_args()

    config = load_config(args.config)
    scenario_names = args.scenario or list(config["scenarios"].keys())
    tickers = sorted(config["companies"].keys())
    market_caps = fetch_market_caps(
        tickers,
        config.get("current_market_caps_override_usd", {}),
        use_live=not args.no_live_market_caps,
    )

    results = [simulate_scenario(config, name, market_caps) for name in scenario_names]
    flat_rows = [row for result in results for row in result["rows"]]

    today = datetime.today().strftime("%Y-%m-%d")
    output_path = os.path.join(args.output_dir, f"ai_hardware_scenarios_{today}.csv")
    write_csv(output_path, flat_rows)
    print_summary(results)
    print()
    print(f"Wrote {output_path}")


if __name__ == "__main__":
    main()
