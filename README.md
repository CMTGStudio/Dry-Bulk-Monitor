# Dry Cargo Ledger

A weekly dry bulk dashboard covering iron ore, steelmaking coal, China imports,
and shipping routes, using the public IMF PortWatch API, published as a static
site.

## Build and serve the static site

```bash
python build_site.py
cd site
python -m http.server 8000
```

The build produces `site/index.html`, `site/data.json`, a 1200×630 `site/og.png`
generated with Matplotlib, and the favicon PNGs. The served page needs no Python
runtime: it is HTML plus Plotly loaded from its CDN and the existing Google Fonts
stylesheet. Rebuild to refresh the data; serving the folder alone
does not refresh it.

For public link previews, supply the final hosting URL so social-image and
canonical URLs are absolute (example URL below):

```bash
python build_site.py --site-url https://example.com/monitor/
```

Without `--site-url`, image URLs are relative to the page. The GitHub Actions
workflow (`.github/workflows/build-site.yml`) rebuilds and commits `site/` three
times a day and on pushes to main that change `market_view.json`, a root `*.py`
file or `requirements.txt`; Vercel deploys each commit. The folder can be
regenerated on any host with Python and `requirements.txt` installed.

If PortWatch is refusing requests ("Too many requests"), rebuild from the PortWatch
data already in `site/data.json`, unchanged, with no PortWatch calls:

```bash
python build_site.py --reuse-data
```

A plain `python build_site.py` does this by itself when PortWatch is still refusing
after its retries (5 attempts per request; on Tuesdays, the release day, up to 15
minutes of waiting in all) because of a rate limit, a 499 "Token Required" or a
connection error, and an earlier `data.json` exists: it prints a warning, and on
GitHub Actions the run shows a "PortWatch unavailable" warning and the commit reads
"Site rebuild ... (PortWatch unavailable, data reused)". PortWatch data that fails a
check still fails the build.

Either way the build reads the latest Tonnage Watch snapshot from the
`tonnage-data` branch with `git fetch`, so it needs the repository's git remote.
`TONNAGE_SNAPSHOT_FILE=path/to/latest.json` reads a local snapshot instead.

### JSON data contract

`data.json` (`schema_version` 1) holds the UTC build time (`updated_at_utc`),
the latest port and route dates (`dates`), the method settings (`method`), the
PortWatch source URLs (`sources`), the at-a-glance cards (`at_a_glance`), the
hand-edited `market_view`, section headlines (`sections`), the Tonnage Watch
counts and timestamps (`tonnage_watch`: `taken_at_utc`, `listened_minutes`,
`totals` and `by_zone` counts, `credit`; null if no snapshot), the caveat figures
quoted in captions (`context_figures`), `public_site_url`, and all seven
measures under `series`: `pilbara`, `brazil`, `hay_point`, `china`, `cape`,
`suez` and `panama`.

Each measure has a `label`, its units, `display_decimals`, `daily_data_to` (the
anchor date; `complete_week_to` repeats it) and:

- `weekly_series`: one row per day since January 2025. The field names come from
  the earlier weekly schema, but each row is the trailing windows ending that day:
  - `week_ending`: the day the windows end on.
  - `four_week_average`: the trailing 28-day total divided by 4 (the headline
    weekly rate). `year_earlier_four_week_average` is the same 364 days back;
    `previous_week_four_week_average` is the same 7 days back.
  - `weekly_total`: the trailing 7-day total. `year_earlier_weekly_total` is the
    same 364 days back, ending on `year_earlier_source_week`.
  - `year_on_year_pct`: the weekly rate against 364 days earlier.
    `week_on_week_pct`: the 7-day total against the 7 days before. Both unrounded.
- `displayed_weeks`: the last 182 rows (26 weeks), the chart window.
- `latest`: the final row plus the card's display strings.
- Units: `weekly_total_unit` is tonnes or bulkers; `average_unit` is Mt or
  bulkers. Unavailable values are `null`, never zero-filled or interpolated.

All fetching and calculation functions live in `data.py`.

### Edit the weekly market view

Edit `market_view.json` to set `week_of`, the bullet-point `view`, and the three
hand-entered freight `rates`, then run `python build_site.py`. The initial copy
and zero rates are placeholders, not live quotes. Remove the file or set
`"view": []` to hide the entire box. Rates are also exported in `site/data.json`.

## Requirements

Python 3.13 or newer (CI uses 3.14). Install dependencies with:

```bash
python -m pip install -r requirements.txt
```

## Project files

- `build_site.py`: static HTML, JSON and social-image build.
- `data.py`: shared PortWatch downloads and calculations.
- `charts.py`, `dbm_style.py`, `content.py`: shared figures, branding and text.
- `site_data.py`, `social_image.py`, `static_layout.css`: static export helpers.
- `market_view.py`, `market_view.json`: the hand-edited weekly view and rates.
- `tonnage_watch.py`: Panama tonnage watch. Listens to Open Waters AIS for a few
  minutes and writes an aggregate snapshot and a ships file. In CI it runs every 30
  minutes (`.github/workflows/tonnage-watch.yml`) and commits to the `tonnage-data`
  branch. The site's Tonnage watch section (`tonnage_site.py`) shows its counts and
  timestamps.
- `schedule_check.py`: lists how many scheduled runs of the site build and the
  tonnage watch actually fired in the last 24 hours (`--hours` to change), against
  how many were scheduled, and names the slots that were skipped. Runs often start
  hours late, so each run is paired with a slot rather than counted in the window.
  Needs the GitHub CLI.
- `coverage_test.py`: AIS coverage test used to pick the tonnage watch region.
- `ais_stream.py`: shared Open Waters connection settings. Reads `AIS_TOKEN` from
  `.env` (gitignored).
- `main.py` and `chart.py`: original scripts, preserved unchanged.

## Data sources

- **IMF PortWatch** (UN Global Platform): public ArcGIS API, no key. Daily port
  and chokepoint estimates built from ship tracking. Feeds everything on the
  site. Credit: "Source: IMF PortWatch, UN Global Platform."
- **Open Waters AIS** (https://openwaters.io/ais/): live AIS stream used by the
  Panama tonnage watch (`tonnage_watch.py`) and the site's Tonnage watch section,
  which shows counts and timestamps only (terms confirmed Dec 2026: credited
  statistics may be displayed; raw ship positions may not be redistributed). Credit: "Contains information from the Open
  Waters AIS volunteer database. Data: AISHub contributors."

## Data and calculations

- Download daily IMF PortWatch records since January 2025, paginated at 1,000
  rows per request.
- Build one continuous daily total per measure. A grouped measure such as the
  Pilbara counts a day only when every port in the group reported; other days
  stay empty, never zero.
- Port tonnage only: if the latest day is under 50% of the median of the
  previous 14 days, treat it as a partial upload and drop it. Route counts skip
  this check.
- Each series is anchored on its own latest date. The headline is the trailing
  28-day total divided by 4: a weekly rate in million tonnes or bulkers.
- "Last 7 days" is the trailing 7-day total, compared with the 7 days before it.
- Year earlier is the same window shifted back 364 days, which keeps weekdays
  aligned. Charts show the last 182 days (26 weeks) against that line.
- A window needs every one of its days. Missing values stay empty (`null` in
  `data.json`), never interpolated or zero-filled, and a comparison without a
  usable baseline is left off the card.

## Checks

```bash
python -m unittest discover -s tests
```

The build itself never commits or pushes; the workflow does that.
