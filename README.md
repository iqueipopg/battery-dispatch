# battery-dispatch

When should a battery in Spain charge and discharge, knowing only what is known before the day-ahead auction?

The goal is to forecast Spanish day-ahead power prices, dispatch a 10 MW / 20 MWh battery on the forecast, and measure how much of the perfect-foresight revenue it keeps.

**Work in progress.** Done so far: price data.

## Data

Day-ahead prices for Spain from [OMIE](https://www.omie.es), the Iberian market operator, from 1 January 2023 to 27 December 2026: 34,968 hours with no gaps.

| year | hours | mean (EUR/MWh) | min | max | hours at or below zero |
|---|---|---|---|---|---|
| 2023 | 8760 | 87.10 | 0.00 | 220.00 | 109 |
| 2024 | 8784 | 63.04 | -2.00 | 193.00 | 784 |
| 2025 | 8760 | 65.29 | -15.00 | 240.00 | 797 |
| 2026 (to 27 Dec) | 8664 | 97.38 | -9.82 | 319.45 | 956 |

Things to handle in the raw files:

- **Clock changes.** Periods are numbered from local midnight, so a day can have 23 or 25 hours. Everything is stored in UTC.
- **15-minute periods.** From 1 October 2025 each day has 96 prices instead of 24. Both the native series and an hourly average are kept.
- **Corrected files.** On three days (28 May 2023, 30 October 2025 and 27 November 2025) the first file is gone and only a later version exists.

Any file that is incomplete, belongs to another day or has the wrong number of periods is rejected. As an outside check, March and April of 2024 and 2026 match the prices on [Energy-Charts](https://www.energy-charts.info) in all 7,315 periods.

## Run it

```bash
pip install -r requirements.txt
python -m battery.omie   # downloads about 1,450 small files into data/
pytest
```

The data is not included in the repository; the command above rebuilds it.

## Next

Price patterns, dispatch with perfect foresight, a fixed-hours rule to beat, the forecast, and the days when it fails.
