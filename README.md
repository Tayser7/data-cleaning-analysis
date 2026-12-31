# NYC 311: cleaning the record before reading it

One month of New York City service requests, cleaned with rules that are written down and tested, then
analysed for the one thing a decision-maker can act on: where the time actually goes.

334,888 requests, June 2026, from the city's own open data API. The dirty parts are not decoration: the
file has requests that close before they open, a city column with 60 spellings for a handful of places, and
3.7% of rows with no usable close date while 96% claim a closed status.

![Time to close by complaint type](charts/chart_02_median_hours_by_type.png)

## The finding

The headline median hides two different services inside one file. Parking and noise complaints close in
about an hour and a half, because a report is checked and closed. Housing, sanitation and health conditions
take days or weeks, because they need an inspection or a repair. Averaging them produces a number that
describes the month's mix rather than the service.

The obvious second finding does not survive its own control. By raw median a phone report takes 48.8 hours
and an app report 2.1, which looks like a channel problem. Compare the same complaint type across channels
and the four high-volume types that arrive through all three channels spread by at most 0.2 hours; the two
slow types take no app reports at all, and there the phone is 13.8 and 18.6 hours faster than online. Calls
lean towards housing and health work and the app towards parking and noise, so the channel is a mix effect
and fixing it would fix nothing.

## What is wrong with the raw file

| Check | Raw file | After cleaning |
| --- | --- | --- |
| Rows | 334,888 | 334,888 |
| Duplicate request keys | 0 | 0 |
| Closed date missing or unparseable | 3.72% | 3.75% |
| City missing | 6.08% | 6.08% |
| Borough unknown | 407 | 395 |
| Coordinates missing | 2.06% | 2.06% |
| Invalid zip | - | 2,835 |
| Closed before created | - | 90 |
| Closed status with no close date | - | 15 |

The table is generated at run time by `cleaning.py` and stored in `output/summary.json`; nothing in it is
typed by hand.

## The cleaning rules

Every rule is a function with its own test, and every rule that changes a row is counted in a log.

- **Dates.** Both timestamps are parsed strictly. An unparseable value becomes missing, never a made-up
  date, and a close date earlier than the open date is cleared because a negative duration would pull every
  average down.
- **Status.** The seven strings in the file map to closed, open or unknown, and rows that claim closed
  without a close date are counted instead of trusted.
- **Place.** The borough comes from the borough column when it holds one of the five names, otherwise from
  the city column through an explicit lookup table. Nothing is guessed from a zip code.
- **Coordinates.** Anything outside the city's bounding box is treated as missing.

Every share in this project is computed over the requests that carry a usable close date, not over every
request: an open request has no time to close, and counting it as a failure would turn a speed measure into
a backlog measure. Cleaning moves the headline median by 0.1 hours, from 5.9 to 6.0. That is the honest result: the errors are
not in the middle of the distribution. They sit in the tail, in the impossible rows, and in the borough
totals that decide which neighbourhood looks slow.

![What the dirty dates do to the headline](charts/chart_06_mess_effect.png)

## Questions answered

| Question | Where | Short answer |
| --- | --- | --- |
| How long does a request take to close? | `output/summary.json` | median 6.0 hours, mean 153.6, 64.2% of the 322,344 closed within a day |
| Which complaint types are slow? | `analysis.py`, chart 2 | Unlawful condition work: unsanitary condition 179 hours, plumbing 173 |
| Which agencies are fast? | chart 3 | NYPD 1.5 hours median at 99.5% of closed requests within a day; HPD 161 hours at 6.3% |
| Does the channel matter? | chart 7, `channel_by_type.csv` | No: within a complaint type the gap is at most 0.2 hours for the fast types, and the phone is faster for the slow ones |
| Which borough is slowest? | chart 4 | Staten Island at 14.2 hours median, on a sixth of Brooklyn's volume |

![Same complaint type, different channel](charts/chart_07_channel_same_type.png)

## Running it

```bash
pip install -r requirements.txt
python download_data.py     # fetches one month of NYC 311 into data/ (about 200 MB)
python analysis.py          # cleans, measures, writes charts/ and output/summary.json
python build_report.py      # writes report/cleaning_report.html and .pdf
python -m pytest tests -q   # the cleaning rules and their measures
```

`build_report.py` prints the PDF through headless Chrome, so a Chrome or Chromium binary has to be on the
path. The CSV is not committed; the download script is.

## What is in the repo

```
clean-project/
├── download_data.py        one month of NYC 311, straight from the city API
├── cleaning.py             the rules, each one a function, each one counted
├── analysis.py             applies the rules, measures, writes charts and summary.json
├── build_report.py         the report, HTML then PDF
├── requirements.txt
├── tests/test_cleaning.py  tests for every rule and for the before/after table
├── charts/                 seven charts, English labels
├── output/                 summary.json and the grouped tables
└── report/                 cleaning_report.html and cleaning_report.pdf
```

## Sources

- NYC Open Data, "311 Service Requests from 2010 to Present", dataset `erm2-nwe9`, published by the NYC
  Office of Technology and Innovation: https://data.cityofnewyork.us/d/erm2-nwe9
- Pulled through the Socrata API with a date filter and an explicit column list, so the extract is
  reproducible and the column set is visible in `download_data.py`.

## Limits

- One month. June 2026 is real but single, and seasonal complaints move with the calendar.
- Time to close is the gap between two timestamps, not the time until the problem was fixed.
- Closed is not the same as resolved, and the file has no field that separates them.
- The 3.7% of rows without a usable close date are left out of every duration figure, so the medians here
  are optimistic if those rows are slow cases that were never closed properly.
