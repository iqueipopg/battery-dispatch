from datetime import date

import pandas as pd

from battery.weather import LEAD_DAYS, request_url, site_mean


def answer(variable, *sites):
    times = [f"2025-06-15T{hour:02d}:00" for hour in range(len(sites[0]))]
    return [{"hourly": {"time": times, f"{variable}_previous_day{LEAD_DAYS}": values}} for values in sites]


def test_every_hour_of_the_day_was_forecast_before_the_auction():
    delivery = pd.Timestamp("2025-06-15", tz="Europe/Madrid")
    auction = delivery - pd.DateOffset(days=1) + pd.Timedelta(hours=12)
    # The last radiation value used is stamped at the end of the day.
    last_issue = delivery + pd.DateOffset(days=1) - pd.Timedelta(days=LEAD_DAYS)
    assert auction - last_issue >= pd.Timedelta(hours=12)  # time for the forecast to be published


def test_the_request_asks_for_the_old_forecast():
    url = request_url("wind_speed_100m", date(2025, 1, 1), date(2025, 1, 2))
    assert f"hourly=wind_speed_100m_previous_day{LEAD_DAYS}" in url


def test_sites_are_averaged_and_a_missing_site_leaves_a_gap():
    mean = site_mean(answer("wind_speed_100m", [10, 20], [30, None]), "wind_speed_100m")
    assert mean.iloc[0] == 20
    assert pd.isna(mean.iloc[1])


def test_radiation_moves_to_the_start_of_its_hour():
    mean = site_mean(answer("shortwave_radiation", [0, 100, 200]), "shortwave_radiation")
    assert mean.iloc[:2].tolist() == [100, 200]
