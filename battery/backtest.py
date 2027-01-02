"""Run the battery on the price forecast and compare it with the ceiling and the 28-day rule.

The schedule is fixed with the forecast, before the auction, and paid at the prices that came out.
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from battery.dispatch import Battery, dispatch_by_day
from battery.omie import TZ
from battery.rule import recent_profile, settle_all


def daily_revenue(schedule: pd.DataFrame) -> pd.Series:
    """Revenue of each local day, in EUR."""
    local = schedule["revenue"].tz_convert(TZ)
    return local.groupby(local.index.normalize().tz_localize(None)).sum()


def compare(forecasts: dict[str, pd.Series], prices: pd.Series, battery: Battery) -> pd.DataFrame:
    """Daily revenue of the ceiling and of a schedule built on each forecast, over the same days."""
    columns = {"ceiling": daily_revenue(dispatch_by_day(prices, battery))}
    for name, forecast in forecasts.items():
        columns[name] = daily_revenue(settle_all(dispatch_by_day(forecast, battery), prices))
    return pd.DataFrame(columns)


def block_bootstrap(daily: pd.Series, block: int = 28, draws: int = 5000, seed: int = 0) -> tuple[float, float]:
    """95% interval for the total, resampling runs of consecutive days to respect their dependence."""
    values = daily.to_numpy()
    n = len(values)
    starts = np.random.default_rng(seed).integers(0, n, size=(draws, -(-n // block)))
    picks = (starts[:, :, None] + np.arange(block)) % n
    totals = values[picks.reshape(draws, -1)[:, :n]].sum(axis=1)
    low, high = np.quantile(totals, [0.025, 0.975])
    return float(low), float(high)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=Path("data"))
    args = parser.parse_args()

    native = pd.read_parquet(args.data / "prices_native.parquet")["price"]
    hourly = pd.read_parquet(args.data / "prices_hourly.parquet")["price"]
    model = pd.read_parquet(args.data / "forecast.parquet")["price"]
    start = model.index[0]
    daily = compare({"rule_28_days": recent_profile(hourly).loc[start:], "model": model}, native.loc[start:], Battery())
    daily.to_parquet(args.data / "backtest.parquet")

    table = daily.groupby(daily.index.year).sum() / 1e3
    table.loc["total"] = table.sum()
    for name in ["rule_28_days", "model"]:
        table[f"{name}_share"] = table[name] / table["ceiling"] * 100
    print(f"Revenue, kEUR, {daily.index[0].date()} to {daily.index[-1].date()}, {len(daily)} days")
    print(table.round(1).to_string())

    gain = daily["model"] - daily["rule_28_days"]
    low, high = block_bootstrap(gain)
    print(f"\nModel minus rule: {gain.sum() / 1e3:.1f} kEUR, 95% interval {low / 1e3:.1f} to {high / 1e3:.1f}")
    print(f"Days the model earns more: {(gain > 0).mean():.1%}, less: {(gain < 0).mean():.1%}")
    print(f"Losing days: {(daily < 0).sum().to_dict()}")


if __name__ == "__main__":
    main()
