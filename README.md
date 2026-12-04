# Dry Cargo Ledger

A weekly dry bulk dashboard covering iron ore, steelmaking coal, China imports,
and shipping routes, using the public IMF PortWatch API. Available as a static
site and as the original Streamlit app.

## Build and serve the static site

```bash
python build_site.py
cd site
python -m http.server 8000
```

The build produces `site/index.html`, `site/data.json`, a 1200×630 `site/og.png`
generated with Matplotlib, and the favicon PNGs. The served page needs no Python
or Streamlit runtime: it is HTML plus Plotly loaded from its CDN and the existing
Google Fonts stylesheet. Rebuild to refresh the data; serving the folder alone
does not refresh it.

For public link previews, supply the final hosting URL so social-image and
canonical URLs are absolute (example URL below):

```bash
python build_site.py --site-url https://example.com/monitor/
```

Without `--site-url`, image URLs are relative to the page. The output folder is
generated and ignored by Git; publish its contents after running the build.
It can be regenerated on any host with Python and `requirements.txt` installed.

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

Both versions import the **same** fetching/calculation functions from `data.py`;
the Streamlit adapters retain their 12-hour cache.

### Edit the weekly market view

Edit `market_view.json` to set `week_of`, the bullet-point `view`, and the three
hand-entered freight `rates`, then run `python build_site.py`. The initial copy
and zero rates are placeholders, not live quotes. Remove the file or set
`"view": []` to hide the entire box. Rates are also exported in `site/data.json`.

## Run

```bash
python3 -m streamlit run app.py --server.address 0.0.0.0 --server.port 5000
```

The Replit Run button now serves the built static page in Preview. The existing
Streamlit app is also configured at `/streamlit/` in Preview and can still be
run directly with the command above. Requires Python 3.13 or newer; dependencies
are listed in `requirements.txt` and `pyproject.toml`.

## Project files

- `app.py` — original Streamlit dashboard and cached data adapters.
- `build_site.py` — static HTML, JSON and social-image build.
- `data.py` — unchanged shared PortWatch downloads and calculations.
- `charts.py`, `dbm_style.py`, `content.py` — shared figures, branding and text.
- `site_data.py`, `social_image.py`, `static_layout.css` — static export helpers.
- `.streamlit/config.toml` — server and light-theme settings.
- `main.py` and `chart.py` — original scripts, preserved unchanged.
- `pyproject.toml` — project metadata and dependencies.

## Data and calculations

- Download paginated daily records since January 2025, cached for 12 hours.
- Sum exports into Monday-to-Sunday weeks. Each group must have all 21 daily
  port observations; incomplete weeks are not treated as zero exports.
- Average four complete weeks and display the latest 26 weeks in million tonnes
  per week. Year-earlier comparisons use a 52-week shift.
- Missing or zero comparison baselines display `N/A`.

## Checks

```bash
python -m unittest discover -s tests
```

The dashboard runs in Preview only; no publishing or GitHub push is performed
by the build.
