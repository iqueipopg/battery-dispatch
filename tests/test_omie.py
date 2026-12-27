from datetime import date

import pandas as pd
import pytest

from battery import omie
from battery.omie import file_name, load, parse, to_hourly


def make_file(day, periods, portugal=10.0):
    """A synthetic OMIE file where the Spanish price equals the period number."""
    rows = [f"{day.year};{day.month:02d};{day.day:02d};{p};{portugal};{p};" for p in range(1, periods + 1)]
    return "\r\n".join(["MARGINALPDBC;", *rows, "*", ""])


@pytest.mark.parametrize(
    ("day", "periods"),
    [
        (date(2024, 6, 15), 24),
        (date(2025, 3, 30), 23),
        (date(2023, 10, 29), 25),
        (date(2025, 9, 30), 24),
        (date(2025, 10, 1), 96),
        (date(2025, 10, 26), 100),
        (date(2026, 3, 29), 92),
    ],
)
def test_every_kind_of_day_has_the_right_length(day, periods):
    prices = parse(make_file(day, periods), day)
    assert len(prices) == periods
    assert prices.index[0] == pd.Timestamp(day, tz="Europe/Madrid")
    assert to_hourly(prices).notna().all()


def test_takes_the_spanish_price_not_the_portuguese_one():
    day = date(2024, 6, 15)
    assert parse(make_file(day, 24, portugal=99.0), day).tolist() == list(range(1, 25))


def test_wrong_number_of_periods_is_rejected():
    day = date(2025, 3, 30)
    with pytest.raises(ValueError, match="expected periods 1 to 23"):
        parse(make_file(day, 24), day)


def test_truncated_file_is_rejected():
    day = date(2024, 6, 15)
    with pytest.raises(ValueError, match="not a complete"):
        parse(make_file(day, 24).replace("*", ""), day)


def test_file_from_another_day_is_rejected():
    with pytest.raises(ValueError, match="another day"):
        parse(make_file(date(2024, 6, 15), 24), date(2024, 6, 16))


def test_quarter_hours_average_into_hours():
    day = date(2025, 10, 1)
    hourly = to_hourly(parse(make_file(day, 96), day))
    assert len(hourly) == 24
    assert hourly.iloc[0] == 2.5


def test_load_joins_hourly_and_quarter_hour_days_without_gaps(tmp_path):
    days = {date(2025, 9, 30): 24, date(2025, 10, 1): 96}
    for day, periods in days.items():
        (tmp_path / file_name(day)).write_text(make_file(day, periods), encoding="latin-1")
    prices, missing = load(min(days), max(days), tmp_path)
    hourly = to_hourly(prices)
    assert missing == []
    assert len(prices) == 120
    assert len(hourly) == 48
    assert hourly.notna().all()


def test_corrected_version_is_used_when_the_first_one_is_gone(tmp_path, monkeypatch):
    day = date(2025, 10, 30)
    published = {file_name(day, 3): make_file(day, 96)}
    monkeypatch.setattr(omie, "fetch", published.get)
    prices, missing = load(day, day, tmp_path)
    assert missing == []
    assert len(prices) == 96
    assert (tmp_path / file_name(day, 3)).exists()


def test_a_day_nobody_published_is_reported_as_missing(tmp_path, monkeypatch):
    first, second = date(2024, 6, 15), date(2024, 6, 16)
    published = {file_name(first): make_file(first, 24)}
    monkeypatch.setattr(omie, "fetch", published.get)
    prices, missing = load(first, second, tmp_path)
    assert missing == [second]
    assert len(prices) == 24
