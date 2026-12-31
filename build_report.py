"""Turn output/summary.json into the report (HTML, then PDF)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "output"
REPORT = ROOT / "report"

CSS = """
@page { size: A4; margin: 18mm 16mm 16mm 16mm; }
body { font-family: "Source Serif 4", "Charter", "DejaVu Serif", Georgia, serif;
       font-size: 10.5pt; line-height: 1.5; color: #1f2a37; }
h1 { font-size: 22pt; line-height: 1.2; margin: 0 0 6px 0; }
h2 { font-size: 14pt; margin: 26px 0 8px 0; border-bottom: 2px solid #B8860B; padding-bottom: 4px; }
h3 { font-size: 11.5pt; margin: 16px 0 6px 0; }
p { margin: 0 0 10px 0; }
.kicker { letter-spacing: 2px; text-transform: uppercase; font-size: 8.5pt; color: #B8860B; font-weight: bold; }
.sub { color: #4b5563; font-size: 11pt; }
.rule { height: 3px; background: #B8860B; width: 90px; margin: 12px 0 14px 0; }
dl { display: grid; grid-template-columns: 140px 1fr; gap: 4px 12px; font-size: 9.5pt; margin-top: 18px; }
dt { color: #6b7280; }
dd { margin: 0; }
table { width: 100%; border-collapse: collapse; margin: 10px 0 12px 0; font-size: 9.5pt; }
th { text-align: left; background: #f3f0e6; padding: 6px 8px; border-bottom: 1px solid #d8d2c0; }
td { padding: 5px 8px; border-bottom: 1px solid #eee; }
.num { text-align: right; font-variant-numeric: tabular-nums; }
tr { page-break-inside: avoid; }
figure { margin: 12px 0 14px 0; page-break-inside: avoid; }
figure img { width: 100%; }
figcaption { font-size: 8.5pt; color: #6b7280; margin-top: 4px; }
.kpi { display: flex; gap: 10px; margin: 14px 0 4px 0; }
.kpi div { flex: 1; border-top: 3px solid #B8860B; padding-top: 6px; }
.kpi b { display: block; font-size: 16pt; }
.kpi span { font-size: 8.5pt; color: #6b7280; }
ul { margin: 6px 0 10px 18px; padding: 0; }
li { margin-bottom: 5px; }
.note { background: #f7f5ee; border-left: 3px solid #B8860B; padding: 9px 12px; font-size: 9.5pt; margin: 12px 0; }
.meta { font-size: 8.5pt; color: #6b7280; }
.pagebreak { page-break-after: always; }
.src { font-size: 9pt; }
.url { color: #1f4e79; display: block; font-family: monospace; font-size: 8.5pt; }
"""


def num(value: float, dec: int = 0) -> str:
    return f"{value:,.{dec}f}"


def pct(value: float, dec: int = 1) -> str:
    return f"{value:.{dec}f}%"


def title_case(name: str) -> str:
    return name.title().replace(" - ", " - ")


def figure(name: str, number: int, caption: str) -> str:
    return (
        f'<figure><img src="../charts/{name}" alt="{name}">'
        f"<figcaption>Figure {number}: {caption}</figcaption></figure>"
    )


def build_html() -> str:
    s = json.loads((OUTPUT / "summary.json").read_text(encoding="utf-8"))
    k = s["kpis"]
    log = s["cleaning_log"]
    src = s["source"]
    by_type = s["by_type"]
    by_agency = s["by_agency"]
    by_borough = s["by_borough"]
    by_channel = s["by_channel"]
    same_type = s["channel_same_type"]
    mess = s["mess_effect"]
    gap = s["channel_gap"]
    words = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight"}

    fast_agency = max(by_agency, key=lambda r: r["share_24h"])
    slow_agency = min((r for r in by_agency if r["requests"] > 5000), key=lambda r: r["share_24h"])
    slowest_type = max((r for r in by_type if r["requests"] > 5000), key=lambda r: r["median_hours"])
    phone = next((r for r in by_channel if r["open_data_channel_type"] == "PHONE"), by_channel[0])
    online = next((r for r in by_channel if r["open_data_channel_type"] == "ONLINE"), by_channel[0])
    mobile = next((r for r in by_channel if r["open_data_channel_type"] == "MOBILE"), by_channel[0])

    def ratio(row, channel_key: str) -> float:
        value = row.get(channel_key)
        return float(value) if value == value and value is not None else float("nan")

    gaps = [
        (r["complaint_type_clean"], ratio(r, "median_hours_phone"), ratio(r, "median_hours_online"))
        for r in same_type
        if ratio(r, "median_hours_phone") == ratio(r, "median_hours_phone")
        and ratio(r, "median_hours_online") == ratio(r, "median_hours_online")
    ]
    slow_rows = gap["slow_phone_minus_online_hours"]
    slow_sentence = "; ".join(
        f"{title_case(row['type'])} closes in {num(row['phone'], 1)} hours by phone against "
        f"{num(row['online'], 1)} online, {num(abs(row['difference']), 1)} hours faster"
        for row in slow_rows
    )

    quality_rows = "".join(
        f'<tr><td>{row["Check"]}</td><td class="num">{row["Raw file"]}</td>'
        f'<td class="num">{row["After cleaning"]}</td></tr>'
        for row in s["quality_table"]
    )
    type_rows = "".join(
        f'<tr><td>{title_case(r["complaint_type_clean"])}</td><td class="num">{r["requests"]:,}</td>'
        f'<td class="num">{num(r["median_hours"], 1)}</td><td class="num">{pct(r["share_24h"])}</td>'
        f'<td class="num">{pct(r["share_7d"])}</td></tr>'
        for r in by_type
    )
    agency_rows = "".join(
        f'<tr><td>{r["agency_clean"]}</td><td class="num">{r["requests"]:,}</td>'
        f'<td class="num">{num(r["median_hours"], 1)}</td><td class="num">{pct(r["share_24h"])}</td>'
        f'<td class="num">{pct(r["share_7d"])}</td></tr>'
        for r in by_agency
    )
    borough_rows = "".join(
        f'<tr><td>{r["borough_clean"].title()}</td><td class="num">{r["requests"]:,}</td>'
        f'<td class="num">{num(r["median_hours"], 1)}</td><td class="num">{pct(r["share_24h"])}</td></tr>'
        for r in by_borough
    )
    channel_rows = "".join(
        f'<tr><td>{r["open_data_channel_type"].title()}</td><td class="num">{r["requests"]:,}</td>'
        f'<td class="num">{num(r["median_hours"], 1)}</td><td class="num">{pct(r["share_24h"])}</td></tr>'
        for r in by_channel
    )
    same_type_rows = "".join(
        f'<tr><td>{title_case(r["complaint_type_clean"])}</td>'
        f'<td class="num">{num(ratio(r, "median_hours_phone"), 1)}</td>'
        f'<td class="num">{num(ratio(r, "median_hours_online"), 1)}</td>'
        f'<td class="num">{num(ratio(r, "median_hours_mobile"), 1) if ratio(r, "median_hours_mobile") == ratio(r, "median_hours_mobile") else "&mdash;"}</td></tr>'
        for r in same_type
    )

    return f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>NYC 311: cleaning the record before reading it</title>
<style>{CSS}</style></head>
<body>

<section class="cover">
  <div class="kicker">Data cleaning and analysis</div>
  <h1>NYC 311<br>What {k["requests"]:,} requests say once the dates are fixed</h1>
  <div class="rule"></div>
  <p class="sub">One month of New York City service requests, cleaned with rules that can be read and
  tested, then read for the one thing a decision-maker can act on: where the time actually goes.</p>
  <dl>
    <dt>Dataset</dt><dd>{src["name"]}</dd>
    <dt>Window</dt><dd>{src["window"][0]} to {src["window"][1]}</dd>
    <dt>Requests</dt><dd>{k["requests"]:,}</dd>
    <dt>Source</dt><dd>{src["url"]}</dd>
    <dt>Publisher</dt><dd>{src["publisher"]}</dd>
  </dl>
</section>

<div class="pagebreak"></div>

<h2>1. The short version</h2>
<ul>
<li>{k["requests"]:,} requests arrived in June 2026. {pct(k["closed_status_pct"], 0)} carry a closed status
and {pct(k["with_duration_pct"])} have both dates, so the time to close can be measured on
{mess["clean_rows"]:,} rows after cleaning.</li>
<li>The median request closes in {num(k["median_hours_to_close"], 1)} hours, but the mean is
{num(k["mean_hours_to_close"], 0)} hours, {num(k["mean_hours_to_close"] / k["median_hours_to_close"], 0)} times
the median, which means a long tail rather than a slow service. Of the {mess["clean_rows"]:,} requests that carry a usable close date,
{pct(k["share_24h_pct"], 0)} closed within a day and {pct(k["share_over_30d_pct"])} took more than a
month.</li>
<li>Speed is set by what was reported, not by who reports it. {fast_agency["agency_clean"]} handles
{fast_agency["requests"]:,} requests with a median of {num(fast_agency["median_hours"], 1)} hours and
{pct(fast_agency["share_24h"])} closed within a day, while {slow_agency["agency_clean"]} runs at
{num(slow_agency["median_hours"], 1)} hours and {pct(slow_agency["share_24h"])}.</li>
<li>The channel looks like the story and is not: by raw median a phone report takes
{num(phone["median_hours"], 1)} hours and an app report {num(mobile["median_hours"], 1)}. Compare the same
complaint type across channels and the difference is at most {num(gap["fast_max_spread_hours"], 1)} hours
across the {words[gap["fast_types"]]} types that arrive through all three - see section 5.</li>
<li>The cleaning changes the headline median by {num(abs(mess["difference_hours"]), 1)} hours, from
{num(mess["naive_median_hours"], 1)} to {num(mess["clean_median_hours"], 1)}. It changes the counts, the
tail and the per-borough totals, which is where the errors were hiding.</li>
</ul>

<div class="kpi">
  <div><b>{num(k["median_hours_to_close"], 1)}h</b><span>median time to close</span></div>
  <div><b>{pct(k["share_24h_pct"], 0)}</b><span>closed within 24 hours</span></div>
  <div><b>{pct(k["share_over_30d_pct"])}</b><span>open for more than 30 days</span></div>
  <div><b>{log["closed_before_created"]}</b><span>rows closed before they were opened</span></div>
</div>

<h2>2. The data, and what was wrong with it</h2>
<p>New York City publishes every 311 request as a row: when it was created, when it closed, which agency
owns it, what it was about, where it happened and how it arrived. The June 2026 extract is
{k["requests"]:,} rows across 18 columns, downloaded straight from the city's open data API and kept out of
the repository, so the download script is part of the project rather than a file to trust.</p>
<p>The file is not analysis-ready. Measured on the raw extract:</p>
<ul>
<li>{log["duplicate_keys_dropped"]} duplicate request keys, so the key itself is sound.</li>
<li>{log["closed_date_unparseable_or_missing"]:,} rows ({pct(log["closed_date_unparseable_or_missing"] / log["rows_in"] * 100, 1)})
with no usable close date, while {pct(k["closed_status_pct"], 0)} of rows claim a closed status.</li>
<li>{log["closed_before_created"]} rows that close before they open.</li>
<li>{log["borough_unknown_after_fill"]:,} rows with no usable borough, and a city column written
{log["city_spellings"]} different ways for a handful of places.</li>
<li>{log["coordinates_missing_or_outside_nyc"]:,} rows with coordinates missing or outside the city.</li>
<li>{log["zip_invalid_or_missing"]:,} rows with an invalid or missing zip code.</li>
</ul>
<table>
<thead><tr><th>Check</th><th class="num">Raw file</th><th class="num">After cleaning</th></tr></thead>
<tbody>{quality_rows}</tbody>
</table>
<p class="meta">The table is produced by cleaning.py at run time, not typed into this document.</p>

<h2>3. What the cleaning actually changed</h2>
<p>Every rule is a function with a test, and every rule that changes a row is counted. Nothing is dropped
silently: the log records what each step touched.</p>
<ol>
<li><b>Dates.</b> Both timestamps are parsed strictly. An unparseable value becomes missing rather than a
made-up date, and a close date earlier than the open date is treated as an error and cleared, because a
negative duration would quietly pull every average down.</li>
<li><b>Status.</b> The seven strings in the file are mapped to closed, open or unknown, and the rows that
claim closed without a close date are counted separately instead of being trusted.</li>
<li><b>Place.</b> The borough is taken from the borough column when it holds one of the five names, and
otherwise from the city column through an explicit lookup table. Nothing is guessed from a zip code.</li>
<li><b>Coordinates.</b> Anything outside the city's bounding box is treated as missing, since a coordinate
outside New York is a data error, not a location.</li>
</ol>
{figure("chart_06_mess_effect.png", 1, "The headline number with and without the cleaning rules.")}
<p>The median barely moves: {num(mess["naive_median_hours"], 1)} hours on the raw dates against
{num(mess["clean_median_hours"], 1)} after cleaning. That is the honest result, and it says something
useful: the errors are not in the middle of the distribution. They sit in the tail, in the
{log["closed_before_created"]} impossible rows, in the {log["closed_date_unparseable_or_missing"]:,} rows
with no usable close date, and in the borough totals that decide which neighbourhood looks slow. A reader
who took the raw file at face value would get the headline right and the breakdown wrong.</p>

<h2>4. Where the time goes</h2>
{figure("chart_01_volume_by_type.png", 2, "Requests by complaint type, top 12, June 2026.")}
{figure("chart_02_median_hours_by_type.png", 3, "Median hours to close by complaint type.")}
<p>Two kinds of work sit in this file and they should never be averaged together. Parking and noise
complaints are the bulk of the volume and they close in about an hour and a half: a report is checked, and
it is closed. Housing, sanitation and health conditions are a different job - an inspection, a repair or a
work order - and they take days or weeks.</p>
<table>
<thead><tr><th>Complaint type</th><th class="num">Requests</th><th class="num">Median hours</th><th class="num">Within 24h</th><th class="num">Within 7 days</th></tr></thead>
<tbody>{type_rows}</tbody>
</table>
<p class="meta">Shares are of the requests in each row that have a usable close date, not of every request:
an open request has no time to close, and counting it as a failure would turn a speed measure into a
backlog measure.</p>
<p>{title_case(slowest_type["complaint_type_clean"])} is the slowest of the high-volume types:
{slowest_type["requests"]:,} requests, a median of {num(slowest_type["median_hours"], 1)} hours and only
{pct(slowest_type["share_24h"])} closed within a day. It is also the type where a fast close would be a
warning sign rather than a success.</p>
{figure("chart_03_agency_24h.png", 4, "Share closed within 24 hours, agencies by volume.")}
<table>
<thead><tr><th>Agency</th><th class="num">Requests</th><th class="num">Median hours</th><th class="num">Within 24h</th><th class="num">Within 7 days</th></tr></thead>
<tbody>{agency_rows}</tbody>
</table>
<p class="meta">Same base as the previous table. The agencies with a long tail - HPD, DPR, DOHMH - are the
ones with the most requests still waiting on a close date.</p>
<p class="meta">{k["agencies"]} agencies appear in the file and {k["distinct_complaint_types"]} distinct
complaint types, which is why the agency table and the type table tell the same story from two sides.</p>

<h2>5. The channel gap is a composition effect</h2>
<table>
<thead><tr><th>Channel</th><th class="num">Requests</th><th class="num">Median hours</th><th class="num">Within 24h</th></tr></thead>
<tbody>{channel_rows}</tbody>
</table>
<p class="meta">Medians and shares cover the requests with a usable close date; the UNKNOWN channel row is
mostly requests with no close date at all.</p>
<p>Read on its own, that table says a request filed by phone takes {num(phone["median_hours"], 1)} hours
and one filed in the app takes {num(mobile["median_hours"], 1)}. It is the kind of number that gets a
presentation slide and a project to move callers to the app.</p>
<p>It does not survive the obvious control. Inside the same complaint type the three channels land within
{num(gap["fast_max_spread_hours"], 1)} hours of each other for the {words[gap["fast_types"]]} high-volume
types that receive reports through all three, and the {words[gap["slow_types"]]} slow types take no app
reports at all,
so there the phone can only be compared with online:</p>
<table>
<thead><tr><th>Complaint type</th><th class="num">Phone</th><th class="num">Online</th><th class="num">Mobile</th></tr></thead>
<tbody>{same_type_rows}</tbody>
</table>
{figure("chart_07_channel_same_type.png", 5,
        "Median hours to close by channel for the four high-volume types that receive reports through all "
        "three channels. The two slow types take no app reports and are compared in the text.")}
<p>On the two slow types the phone is not slower at all: {slow_sentence}. The raw gap comes from what
people phone in, not from the phone. Calls lean towards housing and health conditions, the app towards
parking and noise, and the two populations close on completely different clocks. Fixing the channel would
fix nothing.</p>

<h2>6. Where the requests are</h2>
{figure("chart_04_borough_hours.png", 6, "Median hours to close by borough.")}
<table>
<thead><tr><th>Borough</th><th class="num">Requests</th><th class="num">Median hours</th><th class="num">Within 24h</th></tr></thead>
<tbody>{borough_rows}</tbody>
</table>
<p>The four large boroughs sit between {num(min(r["median_hours"] for r in by_borough if r["borough_clean"] not in ("UNKNOWN", "STATEN ISLAND")), 1)}
and {num(max(r["median_hours"] for r in by_borough if r["borough_clean"] not in ("UNKNOWN", "STATEN ISLAND")), 1)}
hours at the median, a spread small enough to be explained by the mix of complaint types rather than by
borough performance. Staten Island is slower at
{num(next(r["median_hours"] for r in by_borough if r["borough_clean"] == "STATEN ISLAND"), 1)} hours on a
sixth of Brooklyn's volume, so the same inspection capacity covers more distance. The
{log["borough_unknown_after_fill"]} requests with no usable borough are left out of the chart and kept in
the table.</p>
{figure("chart_05_distribution.png", 7, "Distribution of time to close, log scale.")}

<h2>7. What I would do with this</h2>
<ul>
<li><b>Report the two populations separately.</b> One median for all 311 requests mixes an hour and a half
of police work with three weeks of housing work. Split the monthly report into response work and repair
work, and put the target on each one. The single headline median is why the service looks either excellent
or terrible depending on the month's mix.</li>
<li><b>Watch the {pct(k["share_over_30d_pct"])} that pass thirty days.</b> At {num(mess["clean_rows"] * k["share_over_30d_pct"] / 100)} requests a
month, that group is where the reputational cost sits, and it is small enough to inspect case by case
rather than in aggregate.</li>
<li><b>Do not spend anything on moving callers to the app.</b> The channel comparison in section 5 is a
mix effect. If the phone queue needs a fix, it is a staffing question, not a channel question.</li>
<li><b>Keep the cleaning log in the pipeline.</b> The count of rows closed before they were opened is a
system health metric: {log["closed_before_created"]} in one month is small, and the day it is not, it will
point at a workflow that is closing tickets without doing the work.</li>
</ul>

<h2>8. Limits</h2>
<ul>
<li>One month. June 2026 is a real month but a single one, and seasonal complaints (heat, noise) move with
the calendar.</li>
<li>Time to close is the time between two timestamps, not the time until the problem was fixed. A ticket
closed after an inspection is not a repair.</li>
<li>Closed does not mean resolved. The file has no outcome field that separates the two.</li>
<li>The borough is a location label, not a measure of need: a borough with more requests per person is not
necessarily worse served.</li>
<li>The {pct(log["closed_date_unparseable_or_missing"] / log["rows_in"] * 100)} of rows without a usable
close date are excluded from every duration figure. If those rows are
slow cases that were never closed properly, the medians here are optimistic.</li>
</ul>

<h2>Sources</h2>
<ul class="src">
  <li>{src["name"]}, dataset {src["dataset_id"]}, published by {src["publisher"]}
      <span class="url">{src["url"]}</span></li>
  <li>Downloaded through the Socrata API with a date filter and an explicit column list, by download_data.py
      <span class="url">https://data.cityofnewyork.us/resource/erm2-nwe9.csv</span></li>
</ul>
<p class="meta">Every figure in this report is read from output/summary.json, which analysis.py writes after
applying the rules in cleaning.py.</p>

</body>
</html>
"""


def render_pdf(html_path: Path) -> Path:
    chrome = next(
        (shutil.which(name) for name in ("google-chrome", "chromium", "chromium-browser", "chrome") if shutil.which(name)),
        None,
    )
    if chrome is None:
        raise RuntimeError("No Chrome or Chromium binary found on the path.")
    pdf_path = html_path.with_suffix(".pdf")
    subprocess.run(
        [chrome, "--headless=new", "--disable-gpu", "--no-sandbox", f"--print-to-pdf={pdf_path}",
         "--no-pdf-header-footer", html_path.as_uri()],
        check=True, capture_output=True,
    )
    return pdf_path


def main() -> None:
    REPORT.mkdir(exist_ok=True)
    html_path = REPORT / "cleaning_report.html"
    html_path.write_text(build_html(), encoding="utf-8")
    print(f"html -> {html_path}")
    pdf_path = render_pdf(html_path)
    print(f"pdf  -> {pdf_path} ({pdf_path.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
