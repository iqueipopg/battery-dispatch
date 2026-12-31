# battery-dispatch

When should a battery in Spain charge and discharge, knowing only what is known before the day-ahead auction?

The goal is to forecast Spanish day-ahead power prices, dispatch a 10 MW / 20 MWh battery on the forecast, and measure how much of the perfect-foresight revenue it keeps.

**Work in progress.** Done so far: price data, price patterns, the perfect-foresight ceiling and the fixed-hours rules to beat.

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

## Price patterns

![Average day by year](figures/shape_by_year.png)

On the average day of 2024 the dearest hour was 57 EUR/MWh above the cheapest one. In 2026 the gap was 119. That gap is what a battery lives on.

![Average day by month](figures/shape_by_month.png)

The cheap hours sit in the middle of the day and spread out as the days get longer, which is what solar output would do. This is a reading of the price data alone: generation is not in the dataset yet.

Hours at or below zero are mostly a spring event: 36% of all hours in April 2024, 36% in May 2025 and 28% in February 2026.

## The ceiling: perfect foresight

If the battery knew every price in advance, how much could it earn? No forecast can beat this under the same rules, so it is the yardstick for everything that follows. The schedule is a linear programme solved day by day.

| year | revenue (thousand EUR) | EUR per MW and day | cycles per day | revenue with no losses (thousand EUR) |
|---|---|---|---|---|
| 2023 | 473 | 130 | 1.66 | 671 |
| 2024 | 482 | 132 | 1.73 | 627 |
| 2025 | 702 | 192 | 1.93 | 862 |
| 2026 (to 27 Dec) | 914 | 253 | 1.94 | 1157 |

Assumptions:

- 10 MW, 20 MWh and 85% round-trip efficiency, split equally between charging and discharging. The 85% is an assumption, not a measured value.
- The battery starts and ends each day empty. Letting it carry energy overnight adds only 0.6% over the four years.
- Day-ahead market only, and too small to move the price. No fees, taxes or grid charges.
- No cost for wearing out the battery, so nearly two cycles a day is optimistic.
- When prices are negative the battery may charge and discharge within the same period, which means being paid to waste energy.

## The bar: fixed hours

A forecast is only worth having if it beats a rule that needs none. Here the battery follows the average price at each hour of the day over a past period, and never looks at the prices of the day itself. Two versions:

- **Last year**: hours picked once a year, from the whole of the previous calendar year.
- **Last 28 days**: hours picked again every day, from the four weeks up to the day before.

| year | ceiling (thousand EUR) | last year | last 28 days |
|---|---|---|---|
| 2024 | 482 | 375 (78%) | 427 (89%) |
| 2025 | 702 | 575 (82%) | 631 (90%) |
| 2026 (to 27 Dec) | 914 | 728 (80%) | 812 (89%) |
| total | 2098 | 1678 (80%) | 1870 (89%) |

Percentages are the share of the ceiling. 2023 is left out because it has no year before it.

With last year's hours the battery buys before dawn and in the early afternoon, and sells around 07:00-09:00 and 20:00-22:00. It makes two full cycles every day.

The bar is high: four weeks of averages already keep 89% of the ceiling, so a forecast has the remaining 11% to play for. The window length was set at 28 days beforehand; 7, 14 and 56 days give 1886, 1882 and 1825 thousand EUR.

The assumptions are those of the ceiling. The battery accepts whatever price the auction gives.

## Run it

```bash
pip install -r requirements.txt
python -m battery.omie   # downloads about 1,450 small files into data/
python -m battery.patterns   # figures and tables
python -m battery.dispatch   # perfect-foresight revenue
python -m battery.rule   # fixed-hours rules
pytest
```

The data is not included in the repository; the command above rebuilds it.

## Next

The forecast, and the days when it fails.
