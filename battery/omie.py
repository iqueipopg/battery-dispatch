"""Download and clean day-ahead prices for Spain from OMIE, the Iberian market operator.

OMIE publishes one small text file per delivery day. Three details matter when reading it:

- Periods are numbered from local midnight, so a day has 23 or 25 hours when the clocks change.
- A corrected file replaces the original under a new version number (.2, .3...).
- The market moved from hourly to 15-minute periods for delivery on 1 October 2025.
"""

import argparse
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import pandas as pd

URL = "https://www.omie.es/es/file-download?parents=marginalpdbc&filename={name}"
TZ = "Europe/Madrid"
FIRST_QUARTER_HOUR_DAY = date(2025, 10, 1)
VERSIONS = range(1, 6)


def file_name(day: date, version: int = 1) -> str:
    return f"marginalpdbc_{day:%Y%m%d}.{version}"


def fetch(name: str, retries: int = 3) -> str | None:
    """Text of one OMIE file, or None if it does not exist."""
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(URL.format(name=name), timeout=30) as response:
                return response.read().decode("latin-1")
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            if attempt == retries - 1:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == retries - 1:
                raise
        time.sleep(2**attempt)
    return None


def download_day(day: date, raw_dir: Path) -> Path | None:
    """Save the file for one day and return its path, or None if OMIE does not have it."""
    names = [file_name(day, version) for version in VERSIONS]
    for name in names:
        if (raw_dir / name).exists():
            return raw_dir / name
    for name in names:
        text = fetch(name)
        if text is not None:
            parse(text, day)  # never cache a file that does not parse
            (raw_dir / name).write_text(text, encoding="latin-1")
            return raw_dir / name
    return None


def parse(text: str, day: date) -> pd.Series:
    """Spanish prices in EUR/MWh for one delivery day, indexed by the UTC start of each period."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines or lines[0] != "MARGINALPDBC;" or lines[-1] != "*":
        raise ValueError(f"{day}: not a complete marginalpdbc file")
    # year;month;day;period;price in Portugal;price in Spain;
    rows = [line.split(";")[:6] for line in lines[1:-1]]
    if any(tuple(map(int, row[:3])) != (day.year, day.month, day.day) for row in rows):
        raise ValueError(f"{day}: the file contains another day")

    freq = "15min" if day >= FIRST_QUARTER_HOUR_DAY else "h"
    start = pd.Timestamp(day, tz=TZ)
    end = start + pd.DateOffset(days=1)
    index = pd.date_range(start, end, freq=freq, inclusive="left").tz_convert("UTC")
    if [int(row[3]) for row in rows] != list(range(1, len(index) + 1)):
        raise ValueError(f"{day}: expected periods 1 to {len(index)}, got {len(rows)} rows")
    return pd.Series([float(row[5]) for row in rows], index=index, name="price")


def to_hourly(prices: pd.Series) -> pd.Series:
    """Average quarter hours into hours, so both sides of October 2025 can be compared."""
    return prices.resample("h").mean()


def load(start: date, end: date, raw_dir: Path, workers: int = 4) -> tuple[pd.Series, list[date]]:
    """Prices from start to end, both included, plus the days OMIE does not have."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    days = [stamp.date() for stamp in pd.date_range(start, end)]
    with ThreadPoolExecutor(workers) as pool:
        paths = list(pool.map(lambda day: download_day(day, raw_dir), days))
    missing = [day for day, path in zip(days, paths, strict=True) if path is None]
    found = [(day, path) for day, path in zip(days, paths, strict=True) if path is not None]
    if not found:
        raise ValueError("no data in the requested range")
    prices = pd.concat([parse(path.read_text(encoding="latin-1"), day) for day, path in found])
    if not prices.index.is_monotonic_increasing or prices.index.has_duplicates:
        raise ValueError("periods overlap or are out of order")
    return prices, missing


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--start", type=date.fromisoformat, default=date(2023, 1, 1))
    parser.add_argument("--end", type=date.fromisoformat, default=date(2026, 12, 27))
    parser.add_argument("--data", type=Path, default=Path("data"))
    args = parser.parse_args()

    prices, missing = load(args.start, args.end, args.data / "raw" / "omie")
    hourly = to_hourly(prices)
    if not missing and hourly.isna().any():
        raise ValueError("gaps in the hourly series")
    prices.to_frame().to_parquet(args.data / "prices_native.parquet")
    hourly.to_frame().to_parquet(args.data / "prices_hourly.parquet")

    print(f"{args.start} to {args.end}: {len(prices)} periods, {len(hourly)} hours, {len(missing)} missing days")
    for day in missing:
        print(f"  missing {day}")
    local = hourly.tz_convert(TZ)
    summary = local.groupby(local.index.year).agg(
        hours="size", mean="mean", min="min", max="max", at_or_below_zero=lambda x: (x <= 0).sum()
    )
    print(summary.round(2).to_string())


if __name__ == "__main__":
    main()
