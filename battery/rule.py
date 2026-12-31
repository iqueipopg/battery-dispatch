"""Fixed-hours rules: the simple benchmark that a price forecast has to beat.

The battery charges and discharges at hours picked from past average prices, never from the prices of
the day itself. Two versions: hours picked once a year from the year before, and hours picked again
every day from the last four weeks. All of those prices are public before the auction.
"""

import argparse
from pathlib import Path

import pandas as pd

from battery.dispatch import Battery, dispatch_by_day, summarise
from battery.omie import TZ

RECENT_DAYS = 28


def last_year_profile(hourly: pd.Series) -> pd.Series:
    """For each hour, the mean price at that local hour over the previous calendar year."""
    local = hourly.tz_convert(TZ)
    means = local.groupby([local.index.year, local.index.hour]).mean()
    keys = pd.MultiIndex.from_arrays([local.index.year - 1, local.index.hour])
    return pd.Series(means.reindex(keys).to_numpy(), index=hourly.index).dropna()


def recent_profile(hourly: pd.Series, days: int = RECENT_DAYS) -> pd.Series:
    """For each hour, the mean price at that local hour over the previous days, up to the day before."""
    local = hourly.tz_convert(TZ)
    by_day = local.groupby([local.index.date, local.index.hour]).mean().unstack()
    # One missing value is allowed: 02:00 does not exist on the day the clocks go forward.
    means = by_day.rolling(days, min_periods=days - 1).mean().shift(1)
    # Until the window is full there is no profile for the day.
    means.iloc[:days] = float("nan")
    keys = pd.MultiIndex.from_arrays([local.index.date, local.index.hour])
    return pd.Series(means.stack().reindex(keys).to_numpy(), index=hourly.index).dropna()


def settle(plan: pd.DataFrame, prices: pd.Series) -> pd.DataFrame:
    """Revenue of an hourly plan at real prices, holding the power constant within each hour.

    The revenue column of the plan is what it expected to earn; here it is replaced by what it earns.
    """
    prices = prices.tz_convert("UTC")
    power = plan[["charge", "discharge"]].tz_convert("UTC").reindex(prices.index.floor("h"))
    if power.isna().any().any():
        raise ValueError("the plan does not cover every price")
    power.index = prices.index
    hours = (prices.index[1] - prices.index[0]) / pd.Timedelta(hours=1)
    return power.assign(revenue=prices * (power["discharge"] - power["charge"]) * hours)


def settle_all(plan: pd.DataFrame, prices: pd.Series) -> pd.DataFrame:
    """Settle hourly and quarter-hour days separately, because the length of the period changes."""
    local_day = prices.tz_convert(TZ).index.normalize()
    return pd.concat([settle(plan, day) for _, day in prices.groupby(local_day)])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=Path("data"))
    args = parser.parse_args()

    battery = Battery()
    native = pd.read_parquet(args.data / "prices_native.parquet")["price"]
    hourly = pd.read_parquet(args.data / "prices_hourly.parquet")["price"]
    yearly = last_year_profile(hourly)
    # Both rules and the ceiling are compared on the same days: from the second year on.
    profiles = {"last_year": yearly, "last_28_days": recent_profile(hourly).loc[yearly.index[0] :]}
    native = native.loc[yearly.index[0] :]
    ceiling = dispatch_by_day(native, battery)
    top = summarise(ceiling, battery)["revenue_keur"]
    print(f"Ceiling, kEUR\n{top.round(1).to_string()}\nTotal: {top.sum():.0f}\n")

    for name, profile in profiles.items():
        plan = dispatch_by_day(profile, battery)
        schedule = settle_all(plan, native)
        schedule.to_parquet(args.data / f"rule_{name}.parquet")
        table = summarise(schedule, battery)
        table["share_of_ceiling"] = table["revenue_keur"] / top * 100
        local = schedule["revenue"].tz_convert(TZ)
        daily = local.groupby(local.index.date).sum()
        table["losing_days"] = (daily < 0).groupby([day.year for day in daily.index]).sum()
        total = table["revenue_keur"].sum()
        print(f"Rule {name}\n{table.round(2).to_string()}")
        print(f"Total: {total:.0f} kEUR, {total / top.sum():.1%} of the ceiling\n")


if __name__ == "__main__":
    main()
