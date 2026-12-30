"""Best possible battery schedule when prices are known, solved as a linear programme.

With perfect foresight this is the ceiling: no forecast can earn more under the same rules.

The battery sells into the day-ahead market only and is too small to move the price. Charging and
discharging share the power limit, so using both in one period means splitting that period in time.
That only pays when the price is negative.
"""

import argparse
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import sparse
from scipy.optimize import linprog

from battery.omie import TZ

TIE_BREAK = 1e-3  # EUR/MWh on every MWh moved, so that the battery stays idle when moving energy earns nothing


@dataclass(frozen=True)
class Battery:
    power: float = 10.0  # MW, measured at the grid
    capacity: float = 20.0  # MWh stored
    round_trip: float = 0.85  # MWh sold per MWh bought, an assumption

    @property
    def one_way(self) -> float:
        """Losses are split equally between charging and discharging."""
        return self.round_trip**0.5


def dispatch(prices: pd.Series, battery: Battery) -> pd.DataFrame:
    """Schedule with the highest revenue over the whole series, starting and ending empty.

    Columns: charge and discharge in MW at the grid, stored in MWh at the end of each period, revenue in EUR.
    """
    if prices.isna().any():
        raise ValueError("prices contain gaps")
    steps = prices.index[1:] - prices.index[:-1]
    if len(steps) == 0 or steps.nunique() != 1:
        raise ValueError("prices must be evenly spaced")
    hours = steps[0] / pd.Timedelta(hours=1)

    n = len(prices)
    eye, none = sparse.identity(n), sparse.csr_matrix((n, n))
    previous = sparse.diags([np.ones(n - 1)], [-1], shape=(n, n))
    # Variables: charge, discharge, stored. linprog minimises, so revenue enters with its sign changed.
    cost = np.concatenate([(prices + TIE_BREAK) * hours, (TIE_BREAK - prices) * hours, np.zeros(n)])
    balance = sparse.hstack([-battery.one_way * hours * eye, hours / battery.one_way * eye, eye - previous])
    shared_power = sparse.hstack([eye, eye, none])
    last_stored = np.full(n, battery.capacity)
    last_stored[-1] = 0.0
    upper = np.concatenate([np.full(2 * n, battery.power), last_stored])
    result = linprog(
        cost,
        A_ub=shared_power.tocsr(),
        b_ub=np.full(n, battery.power),
        A_eq=balance.tocsr(),
        b_eq=np.zeros(n),
        bounds=np.column_stack([np.zeros(3 * n), upper]),
        method="highs",
    )
    if not result.success:
        raise RuntimeError(result.message)
    charge, discharge, stored = result.x.reshape(3, n)
    revenue = prices.to_numpy() * (discharge - charge) * hours
    return pd.DataFrame(
        {"charge": charge, "discharge": discharge, "stored": stored, "revenue": revenue}, index=prices.index
    )


def dispatch_by_day(prices: pd.Series, battery: Battery) -> pd.DataFrame:
    """Each local day on its own, as in the auction: the battery starts and ends every day empty."""
    local = prices.tz_convert(TZ)
    return pd.concat([dispatch(day, battery) for _, day in local.groupby(local.index.date)])


def summarise(schedule: pd.DataFrame, battery: Battery) -> pd.DataFrame:
    """Revenue and full cycles per year. A cycle is one full capacity taken out of storage."""
    local = schedule.tz_convert(TZ)
    hours = pd.Series(local.index, index=local.index).diff().shift(-1).ffill() / pd.Timedelta(hours=1)
    withdrawn = local["discharge"] * hours / battery.one_way
    year = local.index.year
    days = pd.Series(local.index.date, index=local.index).groupby(year).nunique()
    revenue = local["revenue"].groupby(year).sum()
    return pd.DataFrame(
        {
            "days": days,
            "revenue_keur": revenue / 1e3,
            "eur_per_mw_day": revenue / battery.power / days,
            "cycles_per_day": withdrawn.groupby(year).sum() / battery.capacity / days,
        }
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--round-trip", type=float, default=Battery.round_trip)
    args = parser.parse_args()

    prices = pd.read_parquet(args.data / "prices_native.parquet")["price"]
    battery = Battery(round_trip=args.round_trip)
    lossless = Battery(round_trip=1.0)
    schedule = dispatch_by_day(prices, battery)
    schedule.to_parquet(args.data / "ceiling.parquet")

    table = summarise(schedule, battery)
    table["lossless_keur"] = summarise(dispatch_by_day(prices, lossless), lossless)["revenue_keur"]
    print(f"Perfect foresight, {battery}")
    print(table.round(2).to_string())
    print(f"Total: {schedule['revenue'].sum() / 1e3:.0f} kEUR")


if __name__ == "__main__":
    main()
