import numpy as np
import pandas as pd
import pytest

from battery.backtest import block_bootstrap, compare, daily_revenue
from battery.dispatch import Battery

BATTERY = Battery()


def hourly(seed=0):
    index = pd.date_range("2025-03-28", "2025-04-04", freq="h", tz="Europe/Madrid", inclusive="left")
    return pd.Series(np.random.default_rng(seed).normal(60, 30, len(index)), index=index.tz_convert("UTC"))


def test_a_perfect_forecast_earns_the_ceiling_and_no_forecast_beats_it():
    prices = hourly()
    daily = compare({"perfect": prices, "guess": hourly(seed=1)}, prices, BATTERY)
    assert daily["perfect"].to_numpy() == pytest.approx(daily["ceiling"].to_numpy())
    assert (daily["guess"] <= daily["ceiling"] + 1e-6).all()


def test_the_level_of_the_forecast_does_not_matter_without_losses():
    prices = hourly().abs() + 50
    daily = compare({"forecast": hourly(seed=1).abs() + 50}, prices, Battery(round_trip=1.0))
    shifted = compare({"forecast": hourly(seed=1).abs() + 150}, prices, Battery(round_trip=1.0))
    assert shifted["forecast"].to_numpy() == pytest.approx(daily["forecast"].to_numpy())


def test_daily_revenue_uses_local_days():
    index = pd.DatetimeIndex(["2025-06-01 21:00", "2025-06-01 22:00"], tz="UTC")
    daily = daily_revenue(pd.DataFrame({"revenue": [1.0, 2.0]}, index=index))
    assert daily.to_dict() == {pd.Timestamp("2025-06-01"): 1.0, pd.Timestamp("2025-06-02"): 2.0}


def test_bootstrap_interval_contains_the_total_and_is_tight_for_a_constant():
    values = pd.Series(np.random.default_rng(0).normal(10, 5, 300))
    low, high = block_bootstrap(values, draws=500)
    assert low < values.sum() < high
    assert block_bootstrap(pd.Series(np.ones(100)), draws=50) == (100.0, 100.0)
