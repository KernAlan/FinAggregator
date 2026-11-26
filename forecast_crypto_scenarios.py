"""Macro/world-event mixture model for the 2026-08-10 BTC and ETH outlook.

This is a transparent scenario model, not a claim that crypto returns are normally
distributed. Scenario medians encode causal paths; within-scenario log dispersion
uses current option volatility at short horizons and wider structural uncertainty
at long horizons. The fixed RNG seed makes the published results reproducible.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np


HORIZONS = ["3m", "6m", "12m", "24m", "36m", "60m"]
SPOT = {"BTC": 63_971.0, "ETH": 1_876.0}
SCENARIOS = [
    "normalization_soft_landing",
    "persistent_war_stagflation",
    "recession_then_liquidity_response",
    "policy_adoption_boom",
    "crypto_systemic_failure",
]
BASE_WEIGHTS = np.array([0.52, 0.17, 0.17, 0.10, 0.04])

# Scenario-specific terminal median multipliers versus 2026-08-10 spot.
MEDIANS = {
    "BTC": np.array(
        [
            [1.15, 1.25, 1.50, 2.00, 2.70, 3.50],
            [0.90, 0.85, 0.95, 1.15, 1.40, 1.70],
            [0.85, 0.75, 1.15, 1.75, 2.30, 2.80],
            [1.30, 1.60, 2.30, 3.80, 5.20, 6.50],
            [0.55, 0.45, 0.35, 0.30, 0.25, 0.20],
        ]
    ),
    "ETH": np.array(
        [
            [1.10, 1.18, 1.40, 1.90, 2.40, 2.90],
            [0.85, 0.75, 0.80, 0.90, 1.05, 1.20],
            [0.78, 0.65, 1.00, 1.50, 1.90, 2.30],
            [1.40, 1.90, 3.00, 5.00, 7.00, 9.00],
            [0.45, 0.30, 0.20, 0.15, 0.12, 0.10],
        ]
    ),
}

# Terminal log-price dispersion. Near-term values are anchored to Deribit ATM IV;
# long-term values deliberately widen for policy, adoption, and protocol uncertainty.
LOG_SIGMA = {
    "BTC": np.array([0.18, 0.26, 0.40, 0.60, 0.75, 0.95]),
    "ETH": np.array([0.25, 0.36, 0.55, 0.80, 1.00, 1.25]),
}

WEIGHT_SENSITIVITIES = {
    "base": BASE_WEIGHTS,
    "war_reescalation_plus_10pp": np.array([0.42, 0.27, 0.17, 0.10, 0.04]),
    "recession_plus_10pp": np.array([0.42, 0.17, 0.27, 0.10, 0.04]),
    "adoption_boom_plus_10pp": np.array([0.42, 0.17, 0.17, 0.20, 0.04]),
    "systemic_failure_plus_5pp": np.array([0.47, 0.17, 0.17, 0.10, 0.09]),
}

OUTPUT = Path("data/crypto_macro_scenario_forecast_2026-08-10.json")


def simulate(weights: np.ndarray, paths: int = 500_000, seed: int = 20260810) -> dict:
    rng = np.random.default_rng(seed)
    output: dict[str, dict] = {}
    for asset in ("BTC", "ETH"):
        asset_result = {}
        for h, horizon in enumerate(HORIZONS):
            scenario_index = rng.choice(len(SCENARIOS), size=paths, p=weights)
            terminal_multiple = MEDIANS[asset][scenario_index, h] * np.exp(
                LOG_SIGMA[asset][h] * rng.standard_normal(paths)
            )
            terminal_price = SPOT[asset] * terminal_multiple
            quantiles = np.quantile(terminal_price, [0.10, 0.25, 0.50, 0.75, 0.90])
            asset_result[horizon] = {
                "probability_higher": float(np.mean(terminal_multiple > 1.0)),
                "mean_price": float(np.mean(terminal_price)),
                "p10_price": float(quantiles[0]),
                "p25_price": float(quantiles[1]),
                "median_price": float(quantiles[2]),
                "p75_price": float(quantiles[3]),
                "p90_price": float(quantiles[4]),
            }
        output[asset] = asset_result
    return output


def main() -> None:
    payload = {
        "as_of": "2026-08-10",
        "reference_spot": SPOT,
        "scenario_weights": dict(zip(SCENARIOS, BASE_WEIGHTS.tolist())),
        "scenario_interpretation": {
            "normalization_soft_landing": "Hormuz and energy flows normalize by early 2027; inflation fades; no deep recession; gradual Fed easing.",
            "persistent_war_stagflation": "Middle East disruption or tariff pass-through persists; oil/inflation and real yields stay high.",
            "recession_then_liquidity_response": "Risk assets sell off first; monetary/fiscal liquidity later supports recovery.",
            "policy_adoption_boom": "ETF, corporate/sovereign, stablecoin and tokenization demand materially exceed the base path.",
            "crypto_systemic_failure": "Major protocol, custodian, stablecoin, regulatory, or cryptographic failure causes persistent impairment.",
        },
        "scenario_terminal_median_multipliers": {
            asset: {
                scenario: dict(zip(HORIZONS, MEDIANS[asset][i].tolist()))
                for i, scenario in enumerate(SCENARIOS)
            }
            for asset in ("BTC", "ETH")
        },
        "base_forecast": simulate(BASE_WEIGHTS),
        "weight_sensitivity": {
            label: simulate(weights, paths=250_000, seed=20260810)
            for label, weights in WEIGHT_SENSITIVITIES.items()
        },
        "limitations": [
            "Scenario probabilities and medians are reasoned judgments, not observable facts.",
            "Lognormal within-scenario dispersion understates jumps and path dependence.",
            "Long-horizon tails are more reliable as warnings than as precise quantiles.",
            "Probabilities should be interpreted in bands of at least plus or minus five percentage points.",
        ],
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote {OUTPUT}")


if __name__ == "__main__":
    main()
