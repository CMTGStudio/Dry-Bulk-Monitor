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

### JSON data contract

`data.json` includes a schema version, UTC build timestamp, coverage dates,
method, source URLs, section headlines, contextual figures quoted in captions,
and all seven measures under `series`. Each measure contains:

- `weekly_series`: the full available Sunday-indexed history, including raw
  weekly totals, four-week averages, exactly 52-week-earlier values, previous-week
  averages, and unrounded year-on-year / week-on-week percentages.
- `displayed_weeks`: the last 26 rows used by its chart.
- `latest`: the card's raw values and display formatting.
- Units: weekly totals are tonnes or ships; rolling averages are Mt or ships.
  Unavailable data are JSON `null`, never zero-filled or interpolated.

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
- `coverage_test.py`: AIS coverage test for the tonnage watch. Reads `AIS_TOKEN`
  from `.env` (gitignored).
- `main.py` and `chart.py`: original scripts, preserved unchanged.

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
