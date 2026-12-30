"""Price patterns in the Spanish day-ahead market: the shape of the day and hours at or below zero."""

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm

from battery.omie import TZ

INK, MUTED, GRID = "#191919", "#666666", "#e7e7e7"
YEAR_BLUES = ["#84b9f3", "#338ced", "#1b64be", "#0e3d7e"]
CHEAP_TO_DEAR = LinearSegmentedColormap.from_list("cheap_dear", ["#1b64be", "#84b9f3", "#efefef", "#f3a3a3", "#dc3c3d"])
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def relative_to_daily_mean(prices: pd.Series) -> pd.Series:
    """Price minus the mean of its local day, so dear and cheap years can be compared."""
    local = prices.tz_convert(TZ)
    return local - local.groupby(local.index.date).transform("mean")


def shape_by_year(prices: pd.Series) -> pd.DataFrame:
    """Mean relative price for each local hour (rows) and year (columns)."""
    relative = relative_to_daily_mean(prices)
    return relative.groupby([relative.index.hour, relative.index.year]).mean().unstack()


def shape_by_month(prices: pd.Series) -> pd.DataFrame:
    """Mean relative price for each calendar month (rows) and local hour (columns)."""
    relative = relative_to_daily_mean(prices)
    return relative.groupby([relative.index.month, relative.index.hour]).mean().unstack()


def share_at_or_below_zero(prices: pd.Series) -> pd.DataFrame:
    """Percentage of hours at or below zero for each calendar month (rows) and year (columns)."""
    local = prices.tz_convert(TZ)
    return (local <= 0).groupby([local.index.month, local.index.year]).mean().unstack() * 100


def style(ax: plt.Axes, title: str, subtitle: str) -> None:
    ax.set_title(title, loc="left", fontsize=12, fontweight="bold", color=INK, pad=24)
    ax.text(0, 1.03, subtitle, transform=ax.transAxes, fontsize=9.5, color=MUTED)
    ax.spines[:].set_visible(False)
    ax.tick_params(colors=MUTED, length=0, labelsize=9)


def plot_shape_by_year(shape: pd.DataFrame, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(8, 4.5))
    for color, year in zip(YEAR_BLUES, shape.columns, strict=True):
        ax.plot(shape.index, shape[year], color=color, linewidth=2, label=str(year))
    ax.axhline(0, color="#c2c2c2", linewidth=0.8, zorder=0)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.set_xticks(range(0, 24, 3), [f"{hour:02d}:00" for hour in range(0, 24, 3)])
    ax.legend(frameon=False, fontsize=9, labelcolor=MUTED, loc="upper left", ncols=4)
    ax.set_ylim(top=shape.max().max() * 1.35)
    style(ax, "The gap between midday and evening doubled in two years", "EUR/MWh above or below the mean of the day")
    fig.savefig(path, dpi=160, bbox_inches="tight")
    plt.close(fig)


def plot_shape_by_month(shape: pd.DataFrame, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(8, 4.5))
    norm = TwoSlopeNorm(0, vmin=-60, vmax=60)
    mesh = ax.pcolormesh(shape, cmap=CHEAP_TO_DEAR, norm=norm, edgecolors="white", linewidth=1.5)
    ax.invert_yaxis()
    ax.set_xticks([hour + 0.5 for hour in range(0, 24, 3)], [f"{hour:02d}:00" for hour in range(0, 24, 3)])
    ax.set_yticks([month + 0.5 for month in range(12)], MONTHS)
    bar = fig.colorbar(mesh, ax=ax, pad=0.02, extend="both")
    bar.outline.set_visible(False)
    bar.ax.tick_params(colors=MUTED, length=0, labelsize=9)
    style(ax, "The cheap hours follow the sun", "EUR/MWh above or below the mean of the day, 2023-2026, local time")
    fig.savefig(path, dpi=160, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--figures", type=Path, default=Path("figures"))
    args = parser.parse_args()

    prices = pd.read_parquet(args.data / "prices_hourly.parquet")["price"]
    args.figures.mkdir(exist_ok=True)
    by_year = shape_by_year(prices)
    plot_shape_by_year(by_year, args.figures / "shape_by_year.png")
    plot_shape_by_month(shape_by_month(prices), args.figures / "shape_by_month.png")
    print("Gap between the dearest and the cheapest hour of the average day, EUR/MWh")
    print((by_year.max() - by_year.min()).round(1).to_string())
    print("\nHours at or below zero, %")
    print(share_at_or_below_zero(prices).round(1).to_string())


if __name__ == "__main__":
    main()
