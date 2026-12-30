import pandas as pd
import pytest

from battery.patterns import relative_to_daily_mean, shape_by_month, shape_by_year, share_at_or_below_zero


def hourly(start, end, price):
    index = pd.date_range(start, end, freq="h", tz="Europe/Madrid", inclusive="left").tz_convert("UTC")
    return pd.Series([price(stamp) for stamp in index.tz_convert("Europe/Madrid")], index=index, dtype=float)


def test_the_level_of_the_day_does_not_matter():
    prices = hourly("2024-06-01", "2024-06-03", lambda t: 1000 * t.day + t.hour)
    relative = relative_to_daily_mean(prices)
    assert relative.iloc[0] == relative.iloc[24] == pytest.approx(-11.5)


def test_hours_are_local_in_winter_and_summer():
    prices = hourly("2024-01-01", "2025-01-01", lambda t: 100.0 if t.hour == 21 else 0.0)
    assert shape_by_year(prices)[2024].idxmax() == 21
    assert (shape_by_month(prices).idxmax(axis=1) == 21).all()


def test_zero_itself_counts_as_zero_or_below():
    prices = hourly("2024-06-01", "2024-06-02", lambda t: {0: -1.0, 1: 0.0}.get(t.hour, 5.0))
    assert share_at_or_below_zero(prices).loc[6, 2024] == pytest.approx(100 * 2 / 24)
