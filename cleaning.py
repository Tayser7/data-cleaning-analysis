"""Cleaning rules for the NYC 311 extract.

Every rule is a function so it can be tested on its own, and every rule that
changes a row is counted in a log, so the report can show what was changed
instead of asking the reader to trust the output.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

BOROUGHS = ("BROOKLYN", "QUEENS", "BRONX", "MANHATTAN", "STATEN ISLAND")

# Neighbourhood names that appear in the city column. Only the ones that map to
# a borough without ambiguity are listed; anything else keeps its borough as
# unknown rather than being guessed.
CITY_TO_BOROUGH = {
    "BROOKLYN": "BROOKLYN",
    "BRONX": "BRONX",
    "NEW YORK": "MANHATTAN",
    "MANHATTAN": "MANHATTAN",
    "STATEN ISLAND": "STATEN ISLAND",
    "QUEENS": "QUEENS",
    "JAMAICA": "QUEENS",
    "ASTORIA": "QUEENS",
    "FLUSHING": "QUEENS",
    "RIDGEWOOD": "QUEENS",
    "LONG ISLAND CITY": "QUEENS",
    "FRESH MEADOWS": "QUEENS",
    "CORONA": "QUEENS",
    "FAR ROCKAWAY": "QUEENS",
    "SOUTH OZONE PARK": "QUEENS",
    "WOODSIDE": "QUEENS",
    "BROOKLYN": "BROOKLYN",
    "FORT GREENE": "BROOKLYN",
    "BUSHWICK": "BROOKLYN",
    "CONEY ISLAND": "BROOKLYN",
    "RICHMOND HILL": "QUEENS",
    "SPRINGFIELD GARDENS": "QUEENS",
    "OZONE PARK": "QUEENS",
    "ELMHURST": "QUEENS",
    "MIDDLE VILLAGE": "QUEENS",
    "JACKSON HEIGHTS": "QUEENS",
    "HOWARD BEACH": "QUEENS",
    "ROCKAWAY PARK": "QUEENS",
    "ARVERNE": "QUEENS",
    "STATEN ISLAND": "STATEN ISLAND",
}

CLOSED_STATUSES = {"closed", "resolved"}
OPEN_STATUSES = {"open", "in progress", "assigned", "pending", "started"}

# Rough bounding box for the five boroughs. Anything outside it is a coordinate
# error rather than a real location.
LAT_RANGE = (40.40, 41.00)
LON_RANGE = (-74.30, -73.60)


def normalise_text(value) -> str | None:
    """Upper-case, trim and collapse spaces; missing values stay missing."""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    text = " ".join(str(value).split()).strip().upper()
    return text or None


def to_timestamp(series: pd.Series) -> pd.Series:
    """Parse the ISO timestamps; anything unparseable becomes NaT."""
    return pd.to_datetime(series, errors="coerce", format="ISO8601")


def normalise_borough(borough, city) -> str:
    """A borough from the borough column, or from the city column when it is blank."""
    value = normalise_text(borough)
    if value in BOROUGHS:
        return value
    fallback = CITY_TO_BOROUGH.get(normalise_text(city) or "")
    return fallback or "UNKNOWN"


def normalise_zip(value) -> str | None:
    """Five digits, or None. '11201-1234' and 11201.0 both become '11201'."""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return None
    text = str(value).strip()
    if text.endswith(".0"):
        text = text[:-2]
    digits = "".join(ch for ch in text if ch.isdigit())
    return digits[:5] if len(digits) >= 5 else None


def normalise_status(value) -> str:
    """closed, open or unknown, from the seven status strings in the file."""
    text = (normalise_text(value) or "").lower()
    if text in CLOSED_STATUSES:
        return "closed"
    if text in OPEN_STATUSES:
        return "open"
    return "unknown"


def to_number(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce")


def hours_between(start: pd.Series, end: pd.Series) -> pd.Series:
    """Hours from start to end, negative or missing where the dates do not allow it."""
    return (end - start).dt.total_seconds() / 3600


def clean(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Apply the rules and return the cleaned frame plus a log of what changed."""
    log: dict[str, int] = {}
    out = df.copy()
    log["rows_in"] = len(out)

    # Keys and dates.
    duplicated = int(out["unique_key"].duplicated().sum())
    out = out.drop_duplicates(subset="unique_key", keep="first")
    log["duplicate_keys_dropped"] = duplicated

    out["created_at"] = to_timestamp(out["created_date"])
    out["closed_at"] = to_timestamp(out["closed_date"])
    log["created_date_unparseable"] = int(out["created_at"].isna().sum())
    log["closed_date_unparseable_or_missing"] = int(out["closed_at"].isna().sum())
    out = out[out["created_at"].notna()].copy()

    # A close before the open is a data error, not a fast response. Keep the row,
    # drop the impossible timestamp.
    backwards = out["closed_at"] < out["created_at"]
    log["closed_before_created"] = int(backwards.sum())
    out.loc[backwards, "closed_at"] = pd.NaT

    # Status, and whether the dates agree with it.
    out["status_clean"] = out["status"].map(normalise_status)
    log["status_unknown"] = int((out["status_clean"] == "unknown").sum())
    closed_without_date = (out["status_clean"] == "closed") & out["closed_at"].isna()
    log["closed_status_without_date"] = int(closed_without_date.sum())

    # Geography.
    out["city_clean"] = out["city"].map(normalise_text)
    # How many spellings the raw city column uses, so the report can quote it.
    log["city_spellings"] = int(out["city"].dropna().map(normalise_text).nunique())
    out["borough_clean"] = [
        normalise_borough(b, c) for b, c in zip(out["borough"], out["city"])
    ]
    log["borough_filled_from_city"] = int(
        ((out["borough"].map(normalise_text).isin(BOROUGHS) == False) & (out["borough_clean"] != "UNKNOWN")).sum()
    )
    log["borough_unknown_after_fill"] = int((out["borough_clean"] == "UNKNOWN").sum())
    out["zip_clean"] = out["incident_zip"].map(normalise_zip)
    log["zip_invalid_or_missing"] = int(out["zip_clean"].isna().sum())

    out["lat"] = to_number(out["latitude"])
    out["lon"] = to_number(out["longitude"])
    outside = ~out["lat"].between(*LAT_RANGE) | ~out["lon"].between(*LON_RANGE)
    log["coordinates_missing_or_outside_nyc"] = int((outside | out["lat"].isna() | out["lon"].isna()).sum())
    out.loc[outside, ["lat", "lon"]] = np.nan

    # Durations, in hours. Only meaningful where both ends exist.
    out["hours_to_close"] = hours_between(out["created_at"], out["closed_at"])
    log["rows_with_duration"] = int(out["hours_to_close"].notna().sum())

    out["complaint_type_clean"] = out["complaint_type"].map(normalise_text)
    out["agency_clean"] = out["agency"].map(normalise_text)
    log["rows_out"] = len(out)
    return out, log


def quality_table(raw: pd.DataFrame, cleaned: pd.DataFrame, log: dict) -> pd.DataFrame:
    """The before-and-after table the report prints."""
    def pct_missing(frame: pd.DataFrame, column: str) -> float:
        return round(float(frame[column].isna().mean() * 100), 2)

    rows = [
        ("Rows", f"{len(raw):,}", f"{len(cleaned):,}"),
        ("Duplicate request keys", f"{log['duplicate_keys_dropped']:,}", "0"),
        ("Closed date missing or unparseable", f"{pct_missing(raw, 'closed_date')}%", f"{pct_missing(cleaned, 'closed_at')}%"),
        ("City missing", f"{pct_missing(raw, 'city')}%", f"{pct_missing(cleaned, 'city_clean')}%"),
        ("Borough unknown", f"{int((raw['borough'].map(normalise_text) == 'Unspecified'.upper()).sum()):,}",
         f"{log['borough_unknown_after_fill']:,}"),
        ("Coordinates missing", f"{pct_missing(raw, 'latitude')}%", f"{pct_missing(cleaned, 'lat')}%"),
        ("Invalid zip", "—", f"{log['zip_invalid_or_missing']:,}"),
        ("Closed before created", "—", f"{log['closed_before_created']:,}"),
        ("Closed status with no close date", "—", f"{log['closed_status_without_date']:,}"),
    ]
    return pd.DataFrame(rows, columns=["Check", "Raw file", "After cleaning"])
