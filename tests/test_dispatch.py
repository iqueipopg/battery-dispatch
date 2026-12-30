import numpy as np
import pandas as pd
import pytest

from battery.dispatch import Battery, dispatch, dispatch_by_day, summarise

LOSSLESS = Battery(power=10, capacity=20, round_trip=1.0)


def series(values, freq="h", start="2024-06-15"):
    return pd.Series(
        values, index=pd.date_range(start, periods=len(values), freq=freq, tz="Europe/Madrid"), dtype=float
    )


def test_buys_the_two_cheapest_hours_and_sells_the_two_dearest():
    schedule = dispatch(series([10, 20, 50, 100, 90, 40]), LOSSLESS)
    assert schedule["charge"].tolist() == pytest.approx([10, 10, 0, 0, 0, 0])
    assert schedule["discharge"].tolist() == pytest.approx([0, 0, 0, 10, 10, 0])
    assert schedule["revenue"].sum() == pytest.approx(10 * (100 + 90 - 10 - 20))


def test_one_cycle_loses_the_round_trip_efficiency():
    schedule = dispatch(series([10, 10, 10, 100, 100, 100]), Battery(round_trip=0.85))
    bought, sold = schedule["charge"].sum(), schedule["discharge"].sum()
    assert sold / bought == pytest.approx(0.85)
    assert schedule["stored"].max() == pytest.approx(20)


@pytest.mark.parametrize(("dear", "trades"), [(110, False), (125, True)])
def test_trades_only_when_the_spread_pays_for_the_losses(dear, trades):
    schedule = dispatch(series([100, 100, dear, dear]), Battery(round_trip=0.85))  # break-even at 100 / 0.85 = 117.6
    assert (schedule["revenue"].sum() > 1) == trades


def test_stays_idle_when_every_price_is_zero():
    schedule = dispatch(series([0] * 24), Battery())
    assert schedule[["charge", "discharge"]].to_numpy() == pytest.approx(0)


def test_cannot_sell_before_it_has_bought():
    assert dispatch(series([100, 50, 10]), LOSSLESS)["revenue"].sum() == pytest.approx(0)


def test_respects_every_limit_on_random_prices():
    battery = Battery()
    prices = series(np.random.default_rng(0).normal(30, 60, 96), freq="15min")
    schedule = dispatch(prices, battery)
    assert (schedule[["charge", "discharge", "stored"]] >= -1e-6).all().all()
    assert (schedule["charge"] + schedule["discharge"] <= battery.power + 1e-6).all()
    assert (schedule["stored"] <= battery.capacity + 1e-6).all()
    assert schedule["stored"].iloc[-1] == pytest.approx(0)
    flow = (schedule["charge"] * battery.one_way - schedule["discharge"] / battery.one_way) * 0.25
    assert flow.cumsum().tolist() == pytest.approx(schedule["stored"].tolist(), abs=1e-6)


def test_the_same_day_in_quarter_hours_earns_the_same():
    hourly = [10, 20, 50, 100, 90, 40]
    quarters = np.repeat(hourly, 4)
    expected = dispatch(series(hourly), Battery())["revenue"].sum()
    assert dispatch(series(quarters, freq="15min"), Battery())["revenue"].sum() == pytest.approx(expected)


def test_nothing_is_carried_from_one_day_to_the_next():
    prices = series([10] * 24 + [100] * 24)
    assert dispatch(prices, LOSSLESS)["revenue"].sum() == pytest.approx(1800)
    assert dispatch_by_day(prices, LOSSLESS)["revenue"].sum() == pytest.approx(0)


@pytest.mark.parametrize(("start", "periods"), [("2024-03-31", 23), ("2024-10-27", 25)])
def test_clock_change_days(start, periods):
    schedule = dispatch_by_day(series(range(periods), start=start), LOSSLESS)
    assert len(schedule) == periods
    assert schedule["stored"].iloc[-1] == pytest.approx(0)


def test_summary_counts_cycles_and_revenue():
    table = summarise(dispatch_by_day(series([10, 10] + [50] * 20 + [100, 100]), LOSSLESS), LOSSLESS)
    assert table.loc[2024, "cycles_per_day"] == pytest.approx(1)
    assert table.loc[2024, "revenue_keur"] == pytest.approx(1.8)


def test_gaps_are_rejected():
    with pytest.raises(ValueError, match="gaps"):
        dispatch(series([1, np.nan, 3]), LOSSLESS)
    with pytest.raises(ValueError, match="evenly spaced"):
        dispatch(series([1, 2, 3, 4]).drop(series([1, 2, 3]).index[1]), LOSSLESS)
