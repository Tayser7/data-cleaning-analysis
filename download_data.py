"""Download one month of NYC 311 service requests into data/.

Source: NYC Open Data, "311 Service Requests from 2010 to Present" (erm2-nwe9),
published by the Office of Technology and Innovation. The Socrata API takes a
filter and a column list, so only the columns this project uses are fetched.

The file is about 200 MB and is not committed; run this first.
"""

from __future__ import annotations

import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://data.cityofnewyork.us/resource/erm2-nwe9.csv"
DATA = Path(__file__).resolve().parent / "data"
TARGET = DATA / "nyc311_2026_06.csv"

WINDOW = ("2026-06-01T00:00:00", "2026-06-30T23:59:59")
COLUMNS = [
    "unique_key",
    "created_date",
    "closed_date",
    "agency",
    "agency_name",
    "complaint_type",
    "descriptor",
    "incident_zip",
    "incident_address",
    "city",
    "borough",
    "status",
    "resolution_description",
    "latitude",
    "longitude",
    "open_data_channel_type",
    "address_type",
    "council_district",
]


def url() -> str:
    query = {
        "$select": ",".join(COLUMNS),
        "$where": f"created_date between '{WINDOW[0]}' and '{WINDOW[1]}'",
        "$limit": "400000",
    }
    return f"{BASE}?{urllib.parse.urlencode(query)}"


def main() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    if TARGET.exists() and TARGET.stat().st_size > 1_000_000:
        print(f"cached  {TARGET.name}  {TARGET.stat().st_size / 1e6:.0f} MB")
        return
    with urllib.request.urlopen(url(), timeout=300) as resp:
        TARGET.write_bytes(resp.read())
    print(f"fetched {TARGET.name}  {TARGET.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
