# Dry Bulk Monitor

A Streamlit dashboard of weekly dry bulk exports from six iron ore ports in
Pilbara and Brazil, using the public IMF PortWatch API.

## Run

```bash
python3 -m streamlit run app.py --server.address 0.0.0.0 --server.port 5000
```

The Replit Run button starts the Streamlit app and opens its Preview.
Requires Python 3.13 or newer, plus `streamlit`, `plotly`, `pandas`, and `requests`
(recorded in `pyproject.toml`).

## Project files

- `app.py` — Streamlit dashboard, data download, and calculations.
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

The dashboard runs in Preview only; it has not been published.
