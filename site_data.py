"""Collect the shared calculations and export an explicit, reusable JSON schema."""

from dataclasses import dataclass
import math

import pandas as pd

import data


@dataclass
class Measure:
    key: str
    label: str
    average: pd.Series
    weekly: pd.Series
    daily_data_to: pd.Timestamp
    unit: str = "Mt"
    decimals: int = 1


def weekly_totals(daily, field, average, *, expected_count, ports=None):
    """Export the unsmoothed totals using the existing completeness rules."""
    frame = daily.copy()
    if ports is not None:
        frame = frame[frame["portid"].isin(ports)].copy()
    frame["date"] = pd.to_datetime(frame["date"], errors="raise").dt.normalize()
    frame[field] = pd.to_numeric(frame[field], errors="raise")
    frame = frame[frame["date"] <= average.index[-1]]
    weekly = frame.set_index("date")[field].resample("W-SUN").agg(["sum", "count"])
    return weekly["sum"].where(weekly["count"].eq(expected_count)).reindex(average.index)


def measure(key, label, daily, field, average, daily_to, *, ports=None, ships=False):
    weekly = weekly_totals(
        daily, field, average, expected_count=21 if ports and len(ports) == 3 else 7,
        ports=ports,
    )
    # The additional raw-week export must reproduce the unchanged app averages.
    reconstructed = (weekly / (1 if ships else 1_000_000)).rolling(4, min_periods=4).mean()
    pd.testing.assert_series_equal(
        reconstructed, average, check_names=False, check_freq=False,
        rtol=1e-12, atol=1e-12,
    )
    return Measure(key, label, average, weekly, pd.Timestamp(daily_to),
                   "ships" if ships else "Mt", 0 if ships else 1)


def load_measures():
    """Fetch once per dataset; both formats use the same pure data functions."""
    ports = data.download_data()
    iron, iron_to = data.weekly_averages(ports)
    coal = data.download_coal_exports()
    coal_average = data.coal_weekly_averages(coal)
    china = data.download_china_imports()
    china_average = data.china_weekly_averages(china)
    routes = data.download_shipping_routes()
    route_average = data.route_weekly_averages(routes)
    measures = {}
    for region, key in [("Pilbara", "pilbara"), ("Brazil", "brazil")]:
        selected = [port for port, (_, group) in data.PORTS.items() if group == region]
        measures[key] = measure(
            key, region, ports, "export_dry_bulk", iron[region], iron_to, ports=selected,
        )
    measures["hay_point"] = measure(
        "hay_point", "Hay Point", coal, "export_dry_bulk", coal_average,
        pd.to_datetime(coal["date"]).max(),
    )
    measures["china"] = measure(
        "china", "China imports", china, "imports", china_average,
        pd.to_datetime(china["date"]).max(),
    )
    dates = routes.assign(date=pd.to_datetime(routes["date"]))
    routes_to = dates.groupby("portid")["date"].max().min()
    for route, key in zip(data.ROUTES, ["cape", "suez", "panama"]):
        measures[key] = measure(
            key, data.ROUTES[route], routes, "n_dry_bulk", route_average[route],
            routes_to, ports=[route], ships=True,
        )
    return measures


def number(value):
    """Strict JSON has null for unavailable observations, never NaN/Infinity."""
    return None if pd.isna(value) or not math.isfinite(float(value)) else float(value)


def percentage(current, baseline):
    if pd.isna(current) or pd.isna(baseline) or baseline == 0:
        return None
    return number((current / baseline - 1) * 100)


def export_measure(item):
    comparison = data.weekly_comparison(item.average)
    previous = comparison["current"].shift(1)
    prior_weekly = item.weekly.shift(52)
    rows = []
    for date, row in comparison.iterrows():
        rows.append({
            "week_ending": date.date().isoformat(),
            "year_earlier_source_week": (date - pd.Timedelta(weeks=52)).date().isoformat(),
            "weekly_total": number(item.weekly.loc[date]),
            "year_earlier_weekly_total": number(prior_weekly.loc[date]),
            "four_week_average": number(row["current"]),
            "year_earlier_four_week_average": number(row["earlier"]),
            "previous_week_four_week_average": number(previous.loc[date]),
            "year_on_year_pct": percentage(row["current"], row["earlier"]),
            "week_on_week_pct": percentage(row["current"], previous.loc[date]),
        })
    latest, yoy, wow = data.reading(item.average)
    return {
        "label": item.label,
        "weekly_total_unit": "ships" if item.unit == "ships" else "tonnes",
        "average_unit": item.unit,
        "display_decimals": item.decimals,
        "daily_data_to": item.daily_data_to.date().isoformat(),
        "complete_week_to": item.average.index[-1].date().isoformat(),
        "latest": {
            **rows[-1],
            "display_value": f"{latest:,.{item.decimals}f}",
            "display_year_on_year_pct": None if yoy is None else f"{abs(yoy):.1f}%",
            "display_week_on_week_pct": None if wow is None else f"{abs(wow):.1f}%",
        },
        "displayed_weeks": rows[-26:],
        "weekly_series": rows,
    }


def export_snapshot(measures, generated_at):
    return {
        "schema_version": 1,
        "updated_at_utc": generated_at.isoformat().replace("+00:00", "Z"),
        "dates": {
            "issue_iso_week": int(measures["pilbara"].average.index[-1].isocalendar()[1]),
            "ports_week_ending": measures["pilbara"].average.index[-1].date().isoformat(),
            "routes_week_ending": measures["cape"].average.index[-1].date().isoformat(),
        },
        "method": {
            "week_starts": "Monday", "week_ends": "Sunday",
            "rolling_average_weeks": 4, "year_earlier_shift_weeks": 52,
            "chart_window_weeks": 26, "incomplete_weeks": "excluded",
            "missing_values": "null; not interpolated or treated as zero",
        },
        "sources": {"ports": data.URL, "routes": data.CHOKEPOINT_URL},
        "at_a_glance": [
            {"key": "pilbara", "label": "Pilbara iron ore"},
            {"key": "hay_point", "label": "Hay Point coal"},
            {"key": "china", "label": "China imports"},
            {"key": "panama", "label": "Panama transits"},
        ],
        "series": {key: export_measure(item) for key, item in measures.items()},
    }
