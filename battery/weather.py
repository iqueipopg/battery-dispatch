"""Download the weather forecast as it stood two days before each hour.

The day-ahead auction closes at noon on the day before delivery. A one-day-old forecast for the evening
would have been issued after that, so every hour uses the two-day-old one. Using the weather that
actually happened, or a later forecast, would leak the future into the price forecast.

Source: Open-Meteo, previous model runs of ECMWF IFS. It starts on 7 March 2024.
"""

import argparse
import json
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

import pandas as pd

URL = "https://previous-runs-api.open-meteo.com/v1/forecast"
MODEL = "ecmwf_ifs025"
LEAD_DAYS = 2
# Rough locations (latitude, longitude) in regions with a lot of wind, solar or people.
SITES = {
    "wind_speed_100m": [(41.6, -1.0), (42.4, -3.7), (39.0, -1.9), (43.3, -7.6), (36.3, -5.8)],
    "shortwave_radiation": [(38.9, -6.6), (38.9, -3.9), (37.4, -5.6), (37.9, -1.3)],
    "temperature_2m": [(40.4, -3.7), (41.4, 2.2), (37.4, -6.0), (39.5, -0.4)],
}


def request_url(variable: str, start: date, end: date) -> str:
    latitudes, longitudes = zip(*SITES[variable], strict=True)
    query = {
        "latitude": ",".join(map(str, latitudes)),
        "longitude": ",".join(map(str, longitudes)),
        "start_date": start,
        "end_date": end,
        "models": MODEL,
        "hourly": f"{variable}_previous_day{LEAD_DAYS}",
    }
    return f"{URL}?{urlencode(query, safe=',')}"


def fetch(url: str, retries: int = 3) -> list[dict]:
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                return json.load(response)
        except (urllib.error.URLError, TimeoutError):
            if attempt == retries - 1:
                raise
            time.sleep(2**attempt)
    raise RuntimeError("unreachable")


def site_mean(answer: list[dict], variable: str) -> pd.Series:
    """Average over the sites, indexed by the UTC start of each hour."""
    key = f"{variable}_previous_day{LEAD_DAYS}"
    columns = [
        pd.Series(site["hourly"][key], index=pd.to_datetime(site["hourly"]["time"], utc=True), dtype=float)
        for site in answer
    ]
    mean = pd.concat(columns, axis=1).mean(axis=1, skipna=False).rename(variable)
    # Radiation is the average of the hour before the time stamp, so the value for 12:00-13:00 is at 13:00.
    return mean.shift(-1) if variable == "shortwave_radiation" else mean


def load(start: date, end: date) -> pd.DataFrame:
    with ThreadPoolExecutor(len(SITES)) as pool:
        answers = pool.map(lambda variable: fetch(request_url(variable, start, end)), SITES)
        return pd.concat([site_mean(a, v) for v, a in zip(SITES, answers, strict=True)], axis=1).dropna()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--start", type=date.fromisoformat, default=date(2024, 3, 7))
    parser.add_argument("--end", type=date.fromisoformat, default=date(2026, 12, 28))
    parser.add_argument("--data", type=Path, default=Path("data"))
    args = parser.parse_args()

    weather = load(args.start, args.end)
    args.data.mkdir(exist_ok=True)
    weather.to_parquet(args.data / "weather.parquet")
    expected = len(pd.date_range(weather.index[0], weather.index[-1], freq="h"))
    print(f"{weather.index[0]} to {weather.index[-1]}: {len(weather)} hours, {expected - len(weather)} missing")
    print(weather.describe().round(1).to_string())


if __name__ == "__main__":
    main()
