import numpy as np
import pandas as pd
import pytest

from battery.dispatch import Battery, dispatch_by_day
from battery.rule import last_year_profile, recent_profile, settle, settle_all

BATTERY = Battery()


def hourly(start, end, seed=0):
    index = pd.date_range(start, end, freq="h", tz="Europe/Madrid", inclusive="left").tz_convert("UTC")
    return pd.Series(np.random.default_rng(seed).normal(60, 30, len(index)), index=index)


def test_last_year_profile_is_the_mean_of_the_year_before():
    prices = hourly("2023-01-01", "2025-01-01")
    local = prices.tz_convert("Europe/Madrid")
    expected = local[(local.index.year == 2023) & (local.index.hour == 13)].mean()
    profile = last_year_profile(prices).tz_convert("Europe/Madrid")
    assert profile.index[0] == pd.Timestamp("2024-01-01", tz="Europe/Madrid")
    assert profile[profile.index.hour == 13].to_numpy() == pytest.approx(expected)


def test_recent_profile_is_the_mean_of_the_days_before():
    prices = hourly("2024-05-01", "2024-05-10")
    profile = recent_profile(prices, days=7).tz_convert("Europe/Madrid")
    local = prices.tz_convert("Europe/Madrid")
    assert profile.index[0] == pd.Timestamp("2024-05-08", tz="Europe/Madrid")
    assert profile.loc["2024-05-08 13:00+02:00"] == pytest.approx(local[local.index.hour == 13].iloc[:7].mean())


@pytest.mark.parametrize("profile", [last_year_profile, recent_profile])
def test_prices_from_the_day_onwards_do_not_change_the_profile(profile):
    prices = hourly("2023-01-01", "2024-12-31")
    cut = pd.Timestamp("2024-06-15", tz="Europe/Madrid")
    changed = prices.where(prices.index < cut, -999.0)
    day = slice(cut, cut + pd.Timedelta(hours=23))
    assert profile(changed).loc[day].tolist() == pytest.approx(profile(prices).loc[day].tolist())


@pytest.mark.parametrize("profile", [last_year_profile, recent_profile])
def test_clock_changes_leave_no_gaps(profile):
    result = profile(hourly("2023-01-01", "2024-12-31")).loc["2024-01-02":]
    assert (result.index[1:] - result.index[:-1] == pd.Timedelta(hours=1)).all()


def test_knowing_the_prices_earns_the_ceiling_and_guessing_earns_less():
    prices = hourly("2024-03-25", "2024-04-05")
    ceiling = dispatch_by_day(prices, BATTERY)
    assert settle_all(ceiling, prices)["revenue"].sum() == pytest.approx(ceiling["revenue"].sum())
    guess = dispatch_by_day(hourly("2024-03-25", "2024-04-05", seed=1), BATTERY)
    assert settle_all(guess, prices)["revenue"].sum() < ceiling["revenue"].sum()


def test_quarter_hours_are_settled_with_constant_power_within_the_hour():
    index = pd.date_range("2025-11-15", periods=2, freq="h", tz="UTC")
    plan = pd.DataFrame({"charge": [10.0, 0.0], "discharge": [0.0, 8.5]}, index=index)
    quarters = pd.date_range("2025-11-15", periods=8, freq="15min", tz="UTC")
    prices = pd.Series([10.0, 20, 30, 40, 100, 110, 120, 130], index=quarters)
    assert settle(plan, prices)["revenue"].sum() == pytest.approx(8.5 * 115 - 10 * 25)


def test_a_plan_that_misses_hours_is_rejected():
    prices = hourly("2024-06-15", "2024-06-16")
    with pytest.raises(ValueError, match="cover"):
        settle(dispatch_by_day(prices, BATTERY).iloc[:-1], prices)
