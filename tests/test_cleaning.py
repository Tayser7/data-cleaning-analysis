"""Tests for the cleaning rules and the measures built on them."""

import pathlib
import sys

import pandas as pd
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import cleaning  # noqa: E402


def frame(**overrides):
    """One valid request, with fields overridden per test."""
    row = {
        "unique_key": "1",
        "created_date": "2026-06-01T10:00:00.000",
        "closed_date": "2026-06-01T16:00:00.000",
        "agency": "DSNY",
        "agency_name": "Department of Sanitation",
        "complaint_type": "Missed Collection",
        "descriptor": None,
        "incident_zip": "11201",
        "city": "BROOKLYN",
        "borough": "BROOKLYN",
        "status": "Closed",
        "latitude": "40.69",
        "longitude": "-73.99",
        "open_data_channel_type": "PHONE",
        "address_type": "ADDRESS",
    }
    row.update(overrides)
    return pd.DataFrame([row])


def test_normalise_text_trims_and_upper_cases():
    assert cleaning.normalise_text("  ridge   wood ") == "RIDGE WOOD"
    assert cleaning.normalise_text(None) is None
    assert cleaning.normalise_text("   ") is None


def test_to_timestamp_returns_nat_for_junk():
    parsed = cleaning.to_timestamp(pd.Series(["2026-06-01T10:00:00.000", "not a date", None]))
    assert parsed.notna().tolist() == [True, False, False]


def test_normalise_borough_falls_back_to_city():
    assert cleaning.normalise_borough("BROOKLYN", None) == "BROOKLYN"
    assert cleaning.normalise_borough("Unspecified", "JAMAICA") == "QUEENS"
    assert cleaning.normalise_borough("Unspecified", None) == "UNKNOWN"
    # A borough that is not one of the five is not trusted either.
    assert cleaning.normalise_borough("NEW JERSEY", "HOBOKEN") == "UNKNOWN"


def test_normalise_zip_keeps_five_digits_only():
    assert cleaning.normalise_zip("11201-4321") == "11201"
    assert cleaning.normalise_zip("11201.0") == "11201"
    assert cleaning.normalise_zip("123") is None
    assert cleaning.normalise_zip(None) is None


def test_normalise_status_maps_the_seven_strings():
    assert cleaning.normalise_status("Closed") == "closed"
    assert cleaning.normalise_status("In Progress") == "open"
    assert cleaning.normalise_status("Pending") == "open"
    assert cleaning.normalise_status("Unspecified") == "unknown"


def test_hours_between_counts_fractional_hours():
    start = pd.to_datetime(pd.Series(["2026-06-01T10:00:00"]))
    end = pd.to_datetime(pd.Series(["2026-06-01T13:30:00"]))
    assert cleaning.hours_between(start, end).iloc[0] == pytest.approx(3.5)


def test_clean_drops_impossible_close_dates_but_keeps_the_row():
    raw = frame(closed_date="2026-05-31T10:00:00.000")  # closes before it opens
    cleaned, log = cleaning.clean(raw)
    assert len(cleaned) == 1
    assert log["closed_before_created"] == 1
    assert pd.isna(cleaned["closed_at"].iloc[0])
    assert pd.isna(cleaned["hours_to_close"].iloc[0])


def test_clean_flags_closed_status_without_a_close_date():
    raw = frame(closed_date=None)
    cleaned, log = cleaning.clean(raw)
    assert log["closed_status_without_date"] == 1
    assert cleaned["status_clean"].iloc[0] == "closed"


def test_clean_drops_coordinates_outside_the_city():
    raw = frame(latitude="51.5", longitude="-0.12")
    cleaned, log = cleaning.clean(raw)
    assert pd.isna(cleaned["lat"].iloc[0])
    assert log["coordinates_missing_or_outside_nyc"] == 1


def test_clean_removes_duplicate_keys():
    raw = pd.concat([frame(), frame()], ignore_index=True)
    cleaned, log = cleaning.clean(raw)
    assert log["duplicate_keys_dropped"] == 1
    assert len(cleaned) == 1


def test_quality_table_has_a_row_per_check():
    raw = frame()
    cleaned, log = cleaning.clean(raw)
    table = cleaning.quality_table(raw, cleaned, log)
    assert list(table.columns) == ["Check", "Raw file", "After cleaning"]
    assert len(table) >= 8
