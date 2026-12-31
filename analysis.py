"""Clean the NYC 311 extract, then answer the questions the mess hides.

The cleaning rules live in cleaning.py and are tested. This file applies them,
measures how much the cleaning changes the answers, writes the charts and
stores every figure in output/summary.json.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import cleaning

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "nyc311_2026_06.csv"
CHARTS = ROOT / "charts"
OUTPUT = ROOT / "output"

USE_COLUMNS = [
    "unique_key",
    "created_date",
    "closed_date",
    "agency",
    "agency_name",
    "complaint_type",
    "descriptor",
    "incident_zip",
    "city",
    "borough",
    "status",
    "latitude",
    "longitude",
    "open_data_channel_type",
    "address_type",
]

BLUE = "#1f4e79"
GOLD = "#B8860B"
DARK = "#1f2a37"
GREEN = "#2E7D32"
RED = "#C62828"

plt.rcParams.update(
    {
        "figure.dpi": 160,
        "savefig.dpi": 160,
        "font.size": 10,
        "axes.titlesize": 12,
        "axes.titleweight": "bold",
        "axes.grid": True,
        "grid.alpha": 0.25,
        "axes.spines.top": False,
        "axes.spines.right": False,
    }
)


def load_raw() -> pd.DataFrame:
    return pd.read_csv(DATA, usecols=USE_COLUMNS, dtype=str, low_memory=False)


def share_within(hours: pd.Series, limit: float) -> float:
    """Share of the requests that actually closed inside a limit.

    The denominator is the requests with a usable duration, not every request:
    an open request has no time to close, and counting it as a failure would
    quietly turn a service-speed measure into a backlog measure.
    """
    known = hours.dropna()
    if known.empty:
        return float("nan")
    return float((known <= limit).mean() * 100)


def summarise(frame: pd.DataFrame, column: str, top: int = 12) -> pd.DataFrame:
    """Volume, median hours to close and the 24-hour share for one grouping."""
    grouped = (
        frame.groupby(column)
        .agg(
            requests=("unique_key", "size"),
            closed=("status_clean", lambda s: int((s == "closed").sum())),
            with_duration=("hours_to_close", "count"),
            no_close_date=("hours_to_close", lambda s: int(s.isna().sum())),
            median_hours=("hours_to_close", "median"),
            share_24h=("hours_to_close", lambda s: share_within(s, 24)),
            share_7d=("hours_to_close", lambda s: share_within(s, 168)),
        )
        .reset_index()
    )
    grouped["share_24h"] = grouped["share_24h"].round(1)
    grouped["share_7d"] = grouped["share_7d"].round(1)
    grouped["median_hours"] = grouped["median_hours"].round(1)
    grouped = grouped.sort_values("requests", ascending=False).head(top)
    return grouped


def channel_by_type(cleaned: pd.DataFrame, types: list[str]) -> pd.DataFrame:
    """Median hours by channel inside the same complaint type.

    The raw channel comparison mixes complaint types: phone calls lean towards
    housing and health, the app towards parking and noise. Holding the type
    fixed is the only way to say whether the channel itself matters.
    """
    wanted = ("PHONE", "ONLINE", "MOBILE")
    subset = cleaned[
        cleaned["complaint_type_clean"].isin(types)
        & cleaned["open_data_channel_type"].isin(wanted)
        & cleaned["hours_to_close"].notna()
    ]
    table = subset.pivot_table(
        index="complaint_type_clean",
        columns="open_data_channel_type",
        values="hours_to_close",
        aggfunc="median",
    )
    counts = subset.pivot_table(
        index="complaint_type_clean",
        columns="open_data_channel_type",
        values="unique_key",
        aggfunc="count",
    )
    table = table.reindex(columns=list(wanted)).round(1)
    table.columns = [f"median_hours_{c.lower()}" for c in table.columns]
    counts.columns = [f"n_{c.lower()}" for c in counts.columns]
    return table.join(counts).reset_index()


def channel_gap(table: pd.DataFrame) -> dict:
    """The channel spread, split between the types that use all three channels and the rest."""
    fast = table.dropna(subset=["median_hours_phone", "median_hours_online", "median_hours_mobile"])
    slow = table[table["median_hours_mobile"].isna() & table["median_hours_phone"].notna()]
    spreads = (fast[["median_hours_phone", "median_hours_online", "median_hours_mobile"]].max(axis=1)
               - fast[["median_hours_phone", "median_hours_online", "median_hours_mobile"]].min(axis=1))
    return {
        "fast_types": int(len(fast)),
        "fast_max_spread_hours": round(float(spreads.max()), 2) if len(spreads) else None,
        "fast_types_names": fast["complaint_type_clean"].tolist(),
        "slow_types": int(len(slow)),
        "slow_types_names": slow["complaint_type_clean"].tolist(),
        "slow_phone_minus_online_hours": [
            {
                "type": row["complaint_type_clean"],
                "phone": row["median_hours_phone"],
                "online": row["median_hours_online"],
                "difference": round(float(row["median_hours_phone"] - row["median_hours_online"]), 1),
            }
            for _, row in slow.iterrows()
        ],
    }


def naive_median_hours(raw: pd.DataFrame) -> float:
    """What a careless read gives: parse both dates, subtract, take the median."""
    created = cleaning.to_timestamp(raw["created_date"])
    closed = cleaning.to_timestamp(raw["closed_date"])
    hours = (closed - created).dt.total_seconds() / 3600
    return round(float(hours.median()), 1)


def chart_volume_by_type(by_type: pd.DataFrame) -> Path:
    data = by_type.iloc[::-1]
    fig, ax = plt.subplots(figsize=(9.2, 4.8))
    ax.barh(data["complaint_type_clean"], data["requests"], color=BLUE)
    ax.set_xlabel("requests in June 2026")
    ax.set_title("What people reported, top 12 complaint types")
    for y, value in enumerate(data["requests"]):
        ax.text(value + 200, y, f"{value:,}", va="center", fontsize=8.5)
    ax.margins(x=0.12)
    fig.tight_layout()
    path = CHARTS / "chart_01_volume_by_type.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def chart_median_hours(by_type: pd.DataFrame) -> Path:
    data = by_type.dropna(subset=["median_hours"]).sort_values("median_hours")
    fig, ax = plt.subplots(figsize=(9.2, 4.8))
    ax.barh(data["complaint_type_clean"], data["median_hours"], color=GOLD)
    ax.set_xlabel("median hours to close")
    ax.set_title("How long each complaint type takes to close")
    for y, value in enumerate(data["median_hours"]):
        ax.text(value + 1, y, f"{value:,.1f}", va="center", fontsize=8.5)
    ax.margins(x=0.12)
    fig.tight_layout()
    path = CHARTS / "chart_02_median_hours_by_type.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def chart_agency(by_agency: pd.DataFrame) -> Path:
    data = by_agency.head(10).iloc[::-1]
    fig, ax = plt.subplots(figsize=(9.0, 4.4))
    ax.barh(data["agency_clean"], data["share_24h"], color=GREEN)
    ax.set_xlabel("share of closed requests within 24 hours, %")
    ax.set_xlim(0, 100)
    ax.set_title("Fast closures by agency, top 10 by volume")
    for y, (value, n) in enumerate(zip(data["share_24h"], data["requests"])):
        ax.text(value + 1.5, y, f"{value:.0f}% of {n:,}", va="center", fontsize=8.5)
    ax.margins(x=0.18)
    fig.tight_layout()
    path = CHARTS / "chart_03_agency_24h.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def chart_borough(by_borough: pd.DataFrame) -> Path:
    data = by_borough[by_borough["borough_clean"] != "UNKNOWN"]
    fig, ax = plt.subplots(figsize=(8.4, 4.2))
    ax.bar(data["borough_clean"], data["median_hours"], color=BLUE)
    ax.set_ylabel("median hours to close")
    ax.set_title("Time to close by borough")
    for x, value in enumerate(data["median_hours"]):
        ax.text(x, value, f"{value:,.1f}", ha="center", va="bottom", fontsize=9)
    ax.margins(y=0.15)
    fig.tight_layout()
    path = CHARTS / "chart_04_borough_hours.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def chart_distribution(cleaned: pd.DataFrame) -> Path:
    hours = cleaned["hours_to_close"].dropna()
    hours = hours[hours > 0]
    fig, ax = plt.subplots(figsize=(8.6, 4.2))
    bins = np.logspace(np.log10(0.1), np.log10(max(hours.max(), 10)), 45)
    ax.hist(hours, bins=bins, color=GOLD)
    ax.set_xscale("log")
    ax.set_xlabel("hours to close, log scale")
    ax.set_ylabel("requests")
    ax.set_title("Distribution of time to close")
    for value, label in ((24, "1 day"), (168, "1 week"), (720, "1 month")):
        ax.axvline(value, color=RED, ls="--", lw=1)
        ax.text(value, ax.get_ylim()[1] * 0.92, f" {label}", color=RED, fontsize=8.5)
    fig.tight_layout()
    path = CHARTS / "chart_05_distribution.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def chart_channel(channel_same_type: pd.DataFrame) -> Path:
    data = channel_same_type.dropna(subset=["median_hours_phone", "median_hours_mobile"])
    fig, ax = plt.subplots(figsize=(9.2, 4.4))
    x = np.arange(len(data))
    width = 0.27
    for offset, column, colour, label in (
        (-width, "median_hours_mobile", GOLD, "mobile app"),
        (0, "median_hours_online", BLUE, "online"),
        (width, "median_hours_phone", RED, "phone"),
    ):
        ax.bar(x + offset, data[column], width, color=colour, label=label)
    ax.set_xticks(x)
    ax.set_xticklabels([t.title().replace(" - ", " - ") for t in data["complaint_type_clean"]], rotation=18, ha="right", fontsize=8.5)
    ax.set_ylabel("median hours to close")
    ax.set_title("Same complaint type, different channel")
    ax.legend(frameon=False, fontsize=9)
    fig.tight_layout()
    path = CHARTS / "chart_07_channel_same_type.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def chart_mess_effect(comparison: dict) -> Path:
    labels = ["Naive median", "After cleaning"]
    values = [comparison["naive_median_hours"], comparison["clean_median_hours"]]
    fig, ax = plt.subplots(figsize=(6.4, 3.8))
    bars = ax.bar(labels, values, color=[RED, GREEN])
    ax.set_ylabel("median hours to close")
    ax.set_title("What the dirty dates do to the headline number")
    for bar, value in zip(bars, values):
        ax.text(bar.get_x() + bar.get_width() / 2, value, f"{value:,.1f}", ha="center", va="bottom", fontsize=10)
    ax.margins(y=0.18)
    fig.tight_layout()
    path = CHARTS / "chart_06_mess_effect.png"
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def json_safe(value):
    """Replace NaN and NaT with null so the file is valid JSON for any reader."""
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [json_safe(item) for item in value]
    if isinstance(value, float) and value != value:
        return None
    if value is pd.NaT:
        return None
    return value


def build_summary() -> dict:
    raw = load_raw()
    cleaned, log = cleaning.clean(raw)

    by_type = summarise(cleaned, "complaint_type_clean", top=12)
    by_agency = summarise(cleaned, "agency_clean", top=10)
    by_borough = summarise(cleaned, "borough_clean", top=8)
    by_channel = summarise(cleaned, "open_data_channel_type", top=6)
    top_types = [row["complaint_type_clean"] for row in by_type.head(6).to_dict("records")]
    channel_same_type = channel_by_type(cleaned, top_types)

    naive = naive_median_hours(raw)
    clean_median = round(float(cleaned["hours_to_close"].median()), 1)

    duration = cleaned["hours_to_close"].dropna()
    closed_mask = cleaned["status_clean"] == "closed"

    summary = {
        "source": {
            "name": "NYC 311 Service Requests from 2010 to Present",
            "dataset_id": "erm2-nwe9",
            "publisher": "NYC Open Data, Office of Technology and Innovation",
            "url": "https://data.cityofnewyork.us/d/erm2-nwe9",
            "window": ["2026-06-01", "2026-06-30"],
        },
        "cleaning_log": log,
        "quality_table": cleaning.quality_table(raw, cleaned, log).to_dict(orient="records"),
        "kpis": {
            "requests": int(len(cleaned)),
            "closed_status_pct": round(float(closed_mask.mean() * 100), 1),
            "with_duration_pct": round(float(duration.size / len(cleaned) * 100), 1),
            "median_hours_to_close": clean_median,
            "naive_median_hours": naive,
            "mean_hours_to_close": round(float(duration.mean()), 1),
            "share_24h_pct": round(share_within(duration, 24), 1),
            "share_7d_pct": round(share_within(duration, 168), 1),
            "share_over_30d_pct": round(float((duration > 720).mean() * 100), 1),
            "share_base": "requests with a usable close date",
            "distinct_complaint_types": int(cleaned["complaint_type_clean"].nunique()),
            "agencies": int(cleaned["agency_clean"].nunique()),
        },
        "by_type": by_type.to_dict(orient="records"),
        "by_agency": by_agency.to_dict(orient="records"),
        "by_borough": by_borough.to_dict(orient="records"),
        "by_channel": by_channel.to_dict(orient="records"),
        "channel_same_type": channel_same_type.to_dict(orient="records"),
        "channel_gap": channel_gap(channel_same_type),
        "mess_effect": {
            "naive_median_hours": naive,
            "clean_median_hours": clean_median,
            "difference_hours": round(clean_median - naive, 1),
            "naive_rows": int(cleaning.to_timestamp(raw["closed_date"]).notna().sum()),
            "clean_rows": int(duration.size),
        },
    }

    OUTPUT.mkdir(exist_ok=True)
    (OUTPUT / "summary.json").write_text(
        json.dumps(json_safe(summary), indent=2, ensure_ascii=False, allow_nan=False), encoding="utf-8"
    )
    by_type.to_csv(OUTPUT / "by_complaint_type.csv", index=False)
    by_agency.to_csv(OUTPUT / "by_agency.csv", index=False)
    by_borough.to_csv(OUTPUT / "by_borough.csv", index=False)
    channel_same_type.to_csv(OUTPUT / "channel_by_type.csv", index=False)
    cleaned[
        ["unique_key", "created_at", "closed_at", "hours_to_close", "status_clean",
         "borough_clean", "zip_clean", "lat", "lon", "complaint_type_clean", "agency_clean"]
    ].to_parquet(OUTPUT / "cleaned_requests.parquet", index=False) if False else None
    return summary


def main() -> None:
    CHARTS.mkdir(exist_ok=True)
    OUTPUT.mkdir(exist_ok=True)
    summary = build_summary()
    raw = load_raw()
    cleaned, _ = cleaning.clean(raw)

    chart_volume_by_type(pd.DataFrame(summary["by_type"]))
    chart_median_hours(pd.DataFrame(summary["by_type"]))
    chart_agency(pd.DataFrame(summary["by_agency"]))
    chart_borough(pd.DataFrame(summary["by_borough"]))
    chart_distribution(cleaned)
    chart_mess_effect(summary["mess_effect"])
    chart_channel(pd.DataFrame(summary["channel_same_type"]))

    k = summary["kpis"]
    print(f"requests {k['requests']:,}  closed {k['closed_status_pct']}%  median {k['median_hours_to_close']}h")
    print(f"naive median {k['naive_median_hours']}h  within 24h {k['share_24h_pct']}%  over 30d {k['share_over_30d_pct']}%")
    print(f"charts -> {CHARTS}")


if __name__ == "__main__":
    main()
