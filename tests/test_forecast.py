import numpy as np
import pandas as pd
import pytest

from battery.forecast import by_day, errors, ridge, to_series, walk_forward

DAY = "2024-08-15"


def hourly(seed, start="2024-01-01", end="2024-11-15"):
    index = pd.date_range(start, end, freq="h", tz="Europe/Madrid", inclusive="left").tz_convert("UTC")
    return pd.Series(np.random.default_rng(seed).normal(60, 20, len(index)), index=index)


def test_nothing_from_the_day_itself_or_later_enters_except_its_weather_forecast():
    prices, wind = hourly(0), hourly(1)
    cut = pd.Timestamp(DAY, tz="Europe/Madrid")
    forecast = walk_forward(by_day(prices), {"wind": by_day(wind)}, DAY, DAY)
    later_prices = prices.where(prices.index < cut, -999.0)
    later_wind = wind.where(wind.index < cut + pd.DateOffset(days=1), -999.0)
    changed = walk_forward(by_day(later_prices), {"wind": by_day(later_wind)}, DAY, DAY)
    assert changed.to_numpy() == pytest.approx(forecast.to_numpy())


def test_learns_that_wind_lowers_the_price():
    wind = hourly(1)
    prices = 100 - 0.5 * wind
    table = by_day(prices)
    with_wind = errors(walk_forward(table, {"wind": by_day(wind)}, DAY, "2024-08-25"), table)
    without = errors(walk_forward(table, {}, DAY, "2024-08-25"), table)
    assert with_wind.loc["all", "price"] < 0.3 * without.loc["all", "price"]


def test_ridge_without_penalty_recovers_a_line():
    x = np.arange(10.0).reshape(-1, 1)
    assert ridge(x, 3 * x[:, 0] + 2, np.array([20.0]), penalty=0) == pytest.approx(62)


def test_clock_changes_survive_the_round_trip():
    prices = hourly(0)
    table = by_day(prices)
    assert table.notna().all().all()
    back = to_series(table, prices.index)
    assert len(back) == len(prices)
    normal = prices.index.tz_convert("Europe/Madrid").strftime("%m-%d") != "10-27"
    assert back[normal].tolist() == pytest.approx(prices[normal].tolist())


def test_getting_only_the_level_wrong_is_not_a_shape_error():
    table = by_day(hourly(0))
    result = errors(table + 7, table)
    assert result.loc["all", "price"] == pytest.approx(7)
    assert result.loc["all", "shape"] == pytest.approx(0)


def test_too_little_history_is_rejected():
    with pytest.raises(ValueError, match="not enough data"):
        walk_forward(by_day(hourly(0)), {}, "2024-02-15", "2024-02-15")
