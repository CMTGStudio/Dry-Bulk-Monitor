"""Collect trailing-window calculations and export the static site JSON schema."""

from dataclasses import dataclass
import math

import pandas as pd

import data

CHART_WINDOW_DAYS = 182  # 26 weeks
YEAR_SHIFT_DAYS = 364    # 52 weeks, keeps weekdays aligned


@dataclass
class Measure:
    key: str
    label: str
    average: pd.Series          # Daily rolling 28-day sum / 4 (in Mt or ships)
    weekly: pd.Series           # Daily rolling 7-day sum (in tonnes or ships)
    daily_data_to: pd.Timestamp # Anchor date after partial-upload check
    unit: str = "Mt"
    decimals: int = 1


def trailing_daily_series(
    daily: pd.DataFrame,
    field: str,
    *,
    ports: list[str] | None = None,
    drop_partial_latest: bool = True,
) -> tuple[pd.Series, pd.Timestamp]:
    """Build a contiguous daily total series and optionally drop a partial latest upload."""
    frame = daily.copy()
    if ports is not None:
        frame = frame[frame["portid"].isin(ports)].copy()
        missing = set(ports) - set(frame["portid"])
        if missing:
            raise ValueError(f"PortWatch data is missing ports: {', '.join(sorted(missing))}.")
    if frame.empty:
        raise ValueError("PortWatch returned no daily data.")
    frame["date"] = pd.to_datetime(frame["date"], errors="raise").dt.normalize()
    frame[field] = pd.to_numeric(frame[field], errors="raise")
    if frame["date"].isna().any():
        raise ValueError("PortWatch returned missing dates.")

    if ports is not None and len(ports) > 1:
        if frame.duplicated(["date", "portid"]).any():
            raise ValueError("PortWatch returned duplicate daily observations.")
        max_date = frame.groupby("portid")["date"].max().min()
        frame = frame[frame["date"] <= max_date]
        grouped = frame.groupby("date")[field].agg(["sum", "count"])
        totals = grouped["sum"].where(grouped["count"].eq(len(ports)))
    else:
        if frame["date"].duplicated().any():
            raise ValueError("PortWatch returned duplicate daily observations.")
        totals = frame.set_index("date")[field].sort_index()

    if totals.dropna().empty:
        raise ValueError("PortWatch returned no valid daily totals.")
    calendar = pd.date_range(totals.index.min(), totals.index.max(), freq="D")
    series = totals.reindex(calendar)

    # Guard against a partial upload on the latest day (port tonnage series only).
    latest_date = series.last_valid_index()
    if latest_date is None:
        raise ValueError("PortWatch returned no valid daily totals.")
    if drop_partial_latest:
        prev_14 = series.loc[
            latest_date - pd.Timedelta(days=14) : latest_date - pd.Timedelta(days=1)
        ]
        median_14 = prev_14.median()
        if pd.notna(median_14) and series.loc[latest_date] < 0.5 * median_14:
            series = series.loc[: latest_date - pd.Timedelta(days=1)]
            latest_date = series.last_valid_index()
            if latest_date is None:
                raise ValueError("No data left after dropping partial latest day.")
    return series.loc[:latest_date], pd.Timestamp(latest_date)


def trailing_comparison(average: pd.Series) -> pd.DataFrame:
    """Align the daily 28-day weekly rate with the same series shifted 364 days."""
    daily = average.sort_index()
    if not daily.index.is_unique:
        raise ValueError("Chart comparisons require unique dates.")
    calendar = pd.date_range(daily.index.min(), daily.index.max(), freq="D")
    daily = daily.reindex(calendar)
    return pd.DataFrame({"current": daily, "earlier": daily.shift(YEAR_SHIFT_DAYS)})


def trailing_reading(item: Measure) -> tuple[float, float | None, float | None]:
    """Return (28d weekly rate, YoY % vs 364d ago, WoW % last 7d vs prior 7d)."""
    comparison = trailing_comparison(item.average)
    latest = comparison["current"].iloc[-1]
    earlier = comparison["earlier"].iloc[-1]
    weekly = item.weekly.sort_index()
    weekly = weekly.reindex(pd.date_range(weekly.index.min(), weekly.index.max(), freq="D"))
    last_7 = weekly.iloc[-1]
    prev_7 = weekly.shift(7).iloc[-1]
    return (
        float(latest),
        percentage(latest, earlier),
        percentage(last_7, prev_7),
    )


def measure(key, label, daily, field, *, ports=None, ships=False) -> Measure:
    series, anchor_date = trailing_daily_series(
        daily, field, ports=ports, drop_partial_latest=not ships,
    )
    scale = 1.0 if ships else 1_000_000.0
    rolling_28_rate = (series.rolling(window=28, min_periods=28).sum() / scale) / 4.0
    rolling_7 = series.rolling(window=7, min_periods=7).sum()
    if rolling_28_rate.dropna().empty:
        raise ValueError(f"At least 28 consecutive days are needed for {label}.")
    return Measure(
        key=key,
        label=label,
        average=rolling_28_rate,
        weekly=rolling_7,
        daily_data_to=anchor_date,
        unit="bulkers" if ships else "Mt",
        decimals=0 if ships else 1,
    )


def load_measures() -> dict[str, Measure]:
    """Fetch once per dataset and compute trailing 28-day / 7-day windows."""
    data.start_retry_budget()
    ports = data.download_data()
    coal = data.download_coal_exports()
    china = data.download_china_imports()
    routes = data.download_shipping_routes()

    measures: dict[str, Measure] = {}
    for region, key in [("Pilbara", "pilbara"), ("Brazil", "brazil")]:
        selected = [port for port, (_, group) in data.PORTS.items() if group == region]
        measures[key] = measure(
            key, region, ports, "export_dry_bulk", ports=selected,
        )
    measures["hay_point"] = measure(
        "hay_point", "Hay Point", coal, "export_dry_bulk", ports=["port458"],
    )
    measures["china"] = measure(
        "china", "China imports", china, "imports",
    )
    for route, key in zip(data.ROUTES, ["cape", "suez", "panama"]):
        measures[key] = measure(
            key, data.ROUTES[route], routes, "n_dry_bulk", ports=[route], ships=True,
        )
    return measures


def measures_from_export(snapshot: dict) -> dict[str, Measure]:
    """Rebuild the measures from a previously exported data.json, without PortWatch.

    The page only uses each measure's 28-day weekly rate, its 7-day total and its
    anchor date, and data.json keeps all three for every day, so the PortWatch
    figures come back exactly as they were published.
    """
    measures: dict[str, Measure] = {}
    for key, item in snapshot["series"].items():
        rows = item["weekly_series"]
        index = pd.DatetimeIndex([pd.Timestamp(row["week_ending"]) for row in rows])
        average = pd.Series(
            [float("nan") if row["four_week_average"] is None else row["four_week_average"] for row in rows],
            index=index, dtype=float,
        )
        weekly = pd.Series(
            [float("nan") if row["weekly_total"] is None else row["weekly_total"] for row in rows],
            index=index, dtype=float,
        )
        measures[key] = Measure(
            key=key,
            label=item["label"],
            average=average,
            weekly=weekly,
            daily_data_to=pd.Timestamp(item["daily_data_to"]),
            unit=item["average_unit"],
            decimals=item["display_decimals"],
        )
    return measures


def number(value):
    """Strict JSON has null for unavailable observations, never NaN/Infinity."""
    return None if pd.isna(value) or not math.isfinite(float(value)) else float(value)


def percentage(current, baseline):
    if pd.isna(current) or pd.isna(baseline) or baseline == 0:
        return None
    return number((current / baseline - 1) * 100)


def export_measure(item: Measure):
    comparison = trailing_comparison(item.average)
    weekly = item.weekly.sort_index().reindex(comparison.index)
    prior_weekly = weekly.shift(YEAR_SHIFT_DAYS)
    prev_7 = weekly.shift(7)
    prev_28 = comparison["current"].shift(7)
    rows = []
    for date, row in comparison.iterrows():
        rows.append({
            "week_ending": date.date().isoformat(),
            "year_earlier_source_week": (date - pd.Timedelta(days=YEAR_SHIFT_DAYS)).date().isoformat(),
            "weekly_total": number(weekly.loc[date]),
            "year_earlier_weekly_total": number(prior_weekly.loc[date]),
            "four_week_average": number(row["current"]),
            "year_earlier_four_week_average": number(row["earlier"]),
            "previous_week_four_week_average": number(prev_28.loc[date]),
            "year_on_year_pct": percentage(row["current"], row["earlier"]),
            "week_on_week_pct": percentage(weekly.loc[date], prev_7.loc[date]),
        })
    latest, yoy, wow = trailing_reading(item)
    return {
        "label": item.label,
        "weekly_total_unit": "tonnes" if item.unit == "Mt" else item.unit,
        "average_unit": item.unit,
        "display_decimals": item.decimals,
        "daily_data_to": item.daily_data_to.date().isoformat(),
        "complete_week_to": item.daily_data_to.date().isoformat(),
        "latest": {
            **rows[-1],
            "display_value": f"{latest:,.{item.decimals}f}",
            "display_year_on_year_pct": None if yoy is None else f"{abs(yoy):.1f}%",
            "display_week_on_week_pct": None if wow is None else f"{abs(wow):.1f}%",
        },
        "displayed_weeks": rows[-CHART_WINDOW_DAYS:],
        "weekly_series": rows,
    }


def export_snapshot(measures, generated_at):
    ports_to = max(measures[k].daily_data_to for k in ("pilbara", "brazil", "hay_point", "china"))
    routes_to = max(measures[k].daily_data_to for k in ("cape", "suez", "panama"))
    return {
        "schema_version": 1,
        "updated_at_utc": generated_at.isoformat().replace("+00:00", "Z"),
        "dates": {
            "ports_week_ending": ports_to.date().isoformat(),
            "routes_week_ending": routes_to.date().isoformat(),
        },
        "method": {
            "window": "trailing 28 days divided by 4 (weekly rate)",
            "week_on_week": "last 7 days vs previous 7 days",
            "year_earlier_shift_days": YEAR_SHIFT_DAYS,
            "chart_window_days": CHART_WINDOW_DAYS,
            "partial_upload_guard": "drop latest day on port tonnage series if under 50% of previous 14-day median",
            "missing_values": "null; not interpolated or treated as zero",
        },
        "sources": {
            "ports": data.URL,
            "routes": data.CHOKEPOINT_URL,
            "tonnage_watch": "Open Waters AIS (https://openwaters.io/ais/)",
        },
        "at_a_glance": [
            {"key": "pilbara", "label": "Pilbara iron ore"},
            {"key": "hay_point", "label": "Hay Point coal"},
            {"key": "china", "label": "China imports"},
            {"key": "panama", "label": "Panama bulker transits"},
        ],
        "series": {key: export_measure(item) for key, item in measures.items()},
    }
