"""Forecast tomorrow's hourly prices with what is known before the auction closes.

One ridge regression for each hour of the day, fitted again every day on all the days before it. Inputs
are past prices, already published, and the weather forecast issued two days ahead.

The settings were chosen on September to December 2024. The test starts on 1 January 2025.
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from battery.omie import TZ
from battery.rule import recent_profile

PENALTY = 0.05
MIN_TRAINING_DAYS = 120
TEST_START = "2025-01-01"


def by_day(hourly: pd.Series) -> pd.DataFrame:
    """One row per local day and one column per local hour.

    When the clocks change, the repeated hour is averaged and the missing one interpolated.
    """
    local = hourly.tz_convert(TZ)
    table = local.groupby([local.index.date, local.index.hour]).mean().unstack()
    table.index = pd.to_datetime(table.index)
    complete = table.notna().sum(axis=1) >= 23
    return table.interpolate(axis=1).where(complete)


def features(prices: pd.DataFrame, weather: dict[str, pd.DataFrame], hour: int) -> pd.DataFrame:
    """Inputs for one hour of each day. Prices enter with at least one day of delay."""
    yesterday = prices.shift(1)
    columns = {
        "price_1_day_ago": yesterday[hour],
        "price_2_days_ago": prices.shift(2)[hour],
        "price_7_days_ago": prices.shift(7)[hour],
        "price_last_28_days": prices.rolling(28).mean().shift(1)[hour],
        "yesterday_mean": yesterday.mean(axis=1),
        "yesterday_min": yesterday.min(axis=1),
        "yesterday_max": yesterday.max(axis=1),
        "yesterday_last_hour": yesterday[23],
        "week_ago_mean": prices.shift(7).mean(axis=1),
    }
    for name, table in weather.items():
        table = table.reindex(prices.index)
        mean = table.mean(axis=1, skipna=False)
        columns[name] = table[hour]
        columns[f"{name}_day"] = mean
        # The forecast for the day before lets the model see whether it gets windier or sunnier.
        columns[f"{name}_day_before"] = table[hour].shift(1)
        columns[f"{name}_day_before_day"] = mean.shift(1)
    for name, day in {"monday": 0, "saturday": 5, "sunday": 6}.items():
        columns[name] = pd.Series(prices.index.day_of_week == day, index=prices.index, dtype=float)
    return pd.DataFrame(columns)


def ridge(x: np.ndarray, y: np.ndarray, new: np.ndarray, penalty: float = PENALTY) -> float:
    """Fit on standardised inputs and predict one new day. The penalty is per training day."""
    mean, scale = x.mean(axis=0), x.std(axis=0)
    scale[scale == 0] = 1.0
    z = (x - mean) / scale
    weights = np.linalg.solve(z.T @ z + penalty * len(y) * np.eye(x.shape[1]), z.T @ (y - y.mean()))
    return float(y.mean() + (new - mean) / scale @ weights)


def walk_forward(prices: pd.DataFrame, weather: dict[str, pd.DataFrame], start: str, end: str) -> pd.DataFrame:
    """Forecast each day from start to end with models that have only seen the days before it."""
    days = prices.loc[start:end].index
    result = pd.DataFrame(index=days, columns=prices.columns, dtype=float)
    for hour in prices.columns:
        x = features(prices, weather, hour).to_numpy()
        y = prices[hour].to_numpy()
        inputs_ready = np.isfinite(x).all(axis=1)
        for day in days:
            row = prices.index.get_loc(day)
            training = np.flatnonzero(inputs_ready[:row] & np.isfinite(y[:row]))
            if not inputs_ready[row] or len(training) < MIN_TRAINING_DAYS:
                raise ValueError(f"{day.date()}: not enough data to forecast")
            result.loc[day, hour] = ridge(x[training], y[training], x[row])
    return result


def to_series(table: pd.DataFrame, index: pd.DatetimeIndex) -> pd.Series:
    """Back from days and hours to UTC hours, including the days when the clocks change."""
    local = index.tz_convert(TZ)
    keys = pd.MultiIndex.from_arrays([local.normalize().tz_localize(None), local.hour])
    return pd.Series(table.stack().reindex(keys).to_numpy(), index=index, name="price").dropna()


def errors(forecast: pd.DataFrame, actual: pd.DataFrame) -> pd.DataFrame:
    """Mean absolute error per year, of the price and of its distance to the mean of the day.

    The second one matters for a battery, which earns from differences within the day and not from the level.
    """
    actual = actual.loc[forecast.index]
    shape = forecast.sub(forecast.mean(axis=1), axis=0) - actual.sub(actual.mean(axis=1), axis=0)
    daily = pd.DataFrame({"price": (forecast - actual).abs().mean(axis=1), "shape": shape.abs().mean(axis=1)})
    table = daily.groupby(daily.index.year).mean()
    table.loc["all"] = daily.mean()
    return table


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--start", default=TEST_START)
    parser.add_argument("--end", default=None)
    args = parser.parse_args()

    hourly = pd.read_parquet(args.data / "prices_hourly.parquet")["price"]
    raw_weather = pd.read_parquet(args.data / "weather.parquet")
    prices = by_day(hourly)
    weather = {name: by_day(raw_weather[name]) for name in raw_weather}
    end = args.end or str(prices.index[-1].date())
    forecasts = {
        "same as yesterday": prices.shift(1).loc[args.start : end],
        "mean of the last 28 days": by_day(recent_profile(hourly)).loc[args.start : end],
        "model, prices only": walk_forward(prices, {}, args.start, end),
        "model, prices and weather": walk_forward(prices, weather, args.start, end),
    }
    table = pd.concat({name: errors(forecast, prices) for name, forecast in forecasts.items()}, axis=1)
    print(f"Mean absolute error, EUR/MWh, {args.start} to {end}")
    print(table.T.round(2).to_string())
    to_series(forecasts["model, prices and weather"], hourly.index).to_frame().to_parquet(
        args.data / "forecast.parquet"
    )


if __name__ == "__main__":
    main()
