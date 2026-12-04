"""Weekly iron ore export indicators from IMF PortWatch."""

import json

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

import dbm_style as ui

# Configure the page before any Streamlit rendering or cache registration.
ui.page_config()
ui.setup()

from coal_data import coal_weekly_averages, download_coal_exports

URL = (
    "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/"
    "Daily_Ports_Data/FeatureServer/0/query"
)
PORTS = {
    "port955": ("Port Hedland", "Pilbara"),
    "port276": ("Dampier", "Pilbara"),
    "port981": ("Port Walcott", "Pilbara"),
    "port1328": ("Tubarao", "Brazil"),
    "port506": ("Itaqui", "Brazil"),
    "port2045": ("Itaguai", "Brazil"),
}
FOOTER = (
    "Source: IMF PortWatch, UN Global Platform. Estimated volumes from ship "
    "tracking; these run roughly 10-15% below official port figures, so use them "
    "for direction and timing rather than exact tonnages. Analysis: Adam Gormley."
)


@st.cache_data(ttl=43200, show_spinner=False)
def download_data() -> pd.DataFrame:
    """Download all six ports since January 2025 in pages of 1,000."""
    ids = ",".join(f"'{port}'" for port in PORTS)
    rows, offset = [], 0
    retry = Retry(total=2, backoff_factor=1, status_forcelist=[429, 502, 503, 504])
    with requests.Session() as session:
        session.mount("https://", HTTPAdapter(max_retries=retry))
        while True:
            response = session.get(
                URL,
                params={
                    "where": f"portid IN ({ids}) AND year >= 2025",
                    "outFields": "date,portid,export_dry_bulk,portcalls_dry_bulk",
                    "orderByFields": "ObjectId",
                    "resultOffset": offset,
                    "resultRecordCount": 1000,
                    "f": "json",
                },
                timeout=(10, 60),
            )
            response.raise_for_status()
            payload = response.json()
            if "error" in payload:
                raise ValueError(f"PortWatch returned an error: {payload['error']}")
            if "features" not in payload:
                raise ValueError("PortWatch did not return the expected data.")
            batch = [feature["attributes"] for feature in payload["features"]]
            rows.extend(batch)
            if len(batch) < 1000:
                break
            offset += 1000
    if not rows:
        raise ValueError("PortWatch returned no daily data for the selected ports.")
    return pd.DataFrame(rows)


def weekly_averages(daily: pd.DataFrame) -> tuple[pd.DataFrame, pd.Timestamp]:
    """Keep complete Monday–Sunday weeks and calculate four-week means."""
    data = daily.copy()
    data["date"] = pd.to_datetime(data["date"], errors="raise").dt.normalize()
    data["export_dry_bulk"] = pd.to_numeric(data["export_dry_bulk"], errors="raise")
    missing = set(PORTS) - set(data["portid"])
    if missing:
        names = ", ".join(PORTS[port][0] for port in sorted(missing))
        raise ValueError(f"PortWatch data is missing these ports: {names}.")
    if data.duplicated(["date", "portid"]).any():
        raise ValueError("PortWatch returned duplicate daily observations.")
    data["group"] = data["portid"].map(lambda port: PORTS[port][1])

    # Use the shared coverage date, not a newer date from only one port.
    last_day = data.groupby("portid")["date"].max().min()
    last_sunday = last_day - pd.Timedelta(days=(last_day.weekday() + 1) % 7)
    data = data[data["date"] <= last_sunday]
    weekly = data.groupby(
        [pd.Grouper(key="date", freq="W-SUN"), "group"]
    )["export_dry_bulk"].agg(["sum", "count"])
    # Three ports × seven days: missing observations must not become zero exports.
    weekly.loc[weekly["count"] != 21, "sum"] = float("nan")
    exports = weekly["sum"].unstack("group").reindex(columns=["Pilbara", "Brazil"])
    if exports.empty:
        raise ValueError("Not enough data for a complete Monday-to-Sunday week.")
    calendar = pd.date_range(exports.index.min(), last_sunday, freq="W-SUN")
    exports = exports.reindex(calendar)
    means = (exports / 1_000_000).rolling(window=4, min_periods=4).mean()
    valid = means.dropna(how="any")
    if valid.empty:
        raise ValueError("Four consecutive complete weeks are needed for the charts.")
    return means.loc[:valid.index[-1]], last_day


def percent_change(current: float, previous: float) -> str:
    """Avoid misleading comparisons when the baseline is unavailable or zero."""
    if pd.isna(current) or pd.isna(previous) or previous == 0:
        return "N/A"
    return f"{(current / previous - 1) * 100:+.1f}%"


def weekly_comparison(average: pd.Series) -> pd.DataFrame:
    """Use one Sunday index for current values and the exact 52-week lag."""
    weekly = average.sort_index()
    if not weekly.index.is_unique or not (weekly.index.day_of_week == 6).all():
        raise ValueError("Chart comparisons require unique Sunday week-ending dates.")
    calendar = pd.date_range(weekly.index.min(), weekly.index.max(), freq="W-SUN")
    weekly = weekly.reindex(calendar)
    return pd.DataFrame({"current": weekly, "earlier": weekly.shift(52)})


def reading(average: pd.Series) -> tuple[float, float | None, float | None]:
    """Compare the latest reading to the dashed line at exactly the same date."""
    comparison = weekly_comparison(average)
    latest = comparison["current"].iloc[-1]
    def number(previous: float) -> float | None:
        if pd.isna(latest) or pd.isna(previous) or previous == 0:
            return None
        return float((latest / previous - 1) * 100)
    return (
        latest,
        number(comparison["earlier"].iloc[-1]),
        number(comparison["current"].iloc[-2]),
    )


def reading_card(label: str, average: pd.Series, unit="Mt", decimals=1) -> str:
    latest, yoy, wow = reading(average)
    return ui.card(label, latest, unit, yoy=yoy, wow=wow, decimals=decimals)


def comparison_chart(average: pd.Series, label: str) -> go.Figure:
    """Pass the same 26-week series and 52-week comparison to the style module."""
    comparison = weekly_comparison(average).tail(26)
    recent = comparison["current"]
    prior = comparison["earlier"]
    # Explicit lists prevent Plotly from inferring different date coordinates.
    dates = comparison.index.strftime("%Y-%m-%d").tolist()
    figure = go.Figure()
    figure.add_trace(go.Scatter(
        x=dates, y=recent.tolist(), name="This year", mode="lines", connectgaps=False,
    ))
    figure.add_trace(go.Scatter(
        x=dates, y=prior.tolist(), name="A year earlier", mode="lines",
        connectgaps=False,
        line={"dash": "dash"},
        customdata=(prior.index - pd.Timedelta(weeks=52)).strftime("%d %b %Y"),
    ))
    def endpoint(series: pd.Series) -> str:
        date = series.last_valid_index()
        return "date=n/a value=n/a" if date is None else (
            f"date={date:%Y-%m-%d} value={series.loc[date]:.6f}"
        )
    print(
        f"[Dry Bulk Monitor] {label} | This year: {endpoint(recent)} | "
        f"A year earlier (plotted date): {endpoint(prior)}",
        flush=True,
    )
    return figure


def show_group(group: str, average: pd.Series) -> None:
    ui.cards([reading_card(group, average)])
    ui.chart(comparison_chart(average, group), unit="Mt")
    ports = [name for name, region in PORTS.values() if region == group]
    ui.caption(" · ".join(ports))
    if average.shift(52).tail(26).isna().any():
        ui.caption("Year-earlier comparisons are shown only where history is available.")


@st.cache_data(ttl=43200, show_spinner=False)
def download_china_imports() -> pd.DataFrame:
    """Ask PortWatch for daily country totals, rather than individual ports."""
    rows, offset = [], 0
    statistics = [{
        "statisticType": "sum",
        "onStatisticField": "import_dry_bulk",
        "outStatisticFieldName": "imports",
    }]
    with requests.Session() as session:
        retry = Retry(total=2, backoff_factor=1, status_forcelist=[429, 502, 503, 504])
        session.mount("https://", HTTPAdapter(max_retries=retry))
        while True:
            response = session.get(
                URL,
                params={
                    "where": "ISO3='CHN' AND year >= 2025",
                    "outStatistics": json.dumps(statistics),
                    "groupByFieldsForStatistics": "date",
                    "orderByFields": "date",
                    "resultOffset": offset,
                    "resultRecordCount": 1000,
                    "f": "json",
                },
                timeout=(10, 60),
            )
            response.raise_for_status()
            payload = response.json()
            if "error" in payload:
                raise ValueError(f"PortWatch returned an error: {payload['error']}")
            if "features" not in payload:
                raise ValueError("PortWatch did not return the expected China totals.")
            batch = [feature["attributes"] for feature in payload["features"]]
            rows.extend(batch)
            if len(batch) < 1000 and not payload.get("exceededTransferLimit"):
                break
            if not batch:
                raise ValueError("PortWatch pagination stopped before all totals arrived.")
            offset += len(batch)
    if not rows:
        raise ValueError("PortWatch returned no China import data.")
    return pd.DataFrame(rows)


def china_weekly_averages(daily: pd.DataFrame) -> pd.Series:
    """Apply the same complete-week and four-week averaging method to imports."""
    data = daily.copy()
    data["date"] = pd.to_datetime(data["date"], errors="raise").dt.normalize()
    data["imports"] = pd.to_numeric(data["imports"], errors="raise")
    if data.empty or data["date"].isna().any():
        raise ValueError("No valid dates were returned for China imports.")
    if data["date"].duplicated().any():
        raise ValueError("PortWatch returned duplicate daily China totals.")
    last_day = data["date"].max()
    last_sunday = last_day - pd.Timedelta(days=(last_day.weekday() + 1) % 7)
    data = data[data["date"] <= last_sunday]
    weekly = data.set_index("date")["imports"].resample("W-SUN").agg(["sum", "count"])
    weekly.loc[weekly["count"] != 7, "sum"] = float("nan")
    average = (weekly["sum"] / 1_000_000).rolling(4, min_periods=4).mean()
    valid = average.dropna()
    if valid.empty:
        raise ValueError("Four consecutive complete weeks of China data are needed.")
    return average.loc[:valid.index[-1]]


def show_china_imports() -> None:
    try:
        with st.spinner("Loading daily China import totals from IMF PortWatch…"):
            average = china_weekly_averages(download_china_imports())
    except (requests.RequestException, ValueError, KeyError, TypeError) as error:
        ui.section("china", 3, "China imports", "China dry bulk imports")
        st.error(f"Unable to load China import data. {error}")
        if st.button("Retry China imports"):
            download_china_imports.clear()
            st.rerun()
        return

    _, yoy, wow = reading(average)
    ui.section(
        "china", 3, "China imports",
        ui.finding("China's dry bulk imports", yoy, wow),
        f"All dry bulk cargoes · Data to {average.index[-1]:%d %B %Y}",
    )
    numbers, chart = ui.split()
    with numbers:
        ui.cards([reading_card("China imports", average)])
    with chart:
        ui.chart(comparison_chart(average, "China imports"), unit="Mt")
    ui.caption(
        "All dry bulk cargoes (iron ore, coal, grain, bauxite and more) arriving at "
        "Chinese ports. PortWatch overstates recent falls: in October 2026 it shows "
        "imports down about 9% on a year earlier, while China customs data shows iron "
        "ore down 5.1% and coal down 5.5%. Read it for direction, not exact size."
    )
    if average.shift(52).tail(26).isna().any():
        ui.caption("Year-earlier comparisons are shown only where history is available.")


CHOKEPOINT_URL = (
    "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/"
    "Daily_Chokepoints_Data/FeatureServer/0/query"
)
ROUTES = {
    "chokepoint7": "Cape of Good Hope",
    "chokepoint1": "Suez",
    "chokepoint2": "Panama",
}


@st.cache_data(ttl=43200, show_spinner=False)
def download_shipping_routes() -> pd.DataFrame:
    """Download daily dry bulk ship counts for the three chokepoints."""
    ids = ",".join(f"'{route}'" for route in ROUTES)
    rows, offset = [], 0
    retry = Retry(total=2, backoff_factor=1, status_forcelist=[429, 502, 503, 504])
    with requests.Session() as session:
        session.mount("https://", HTTPAdapter(max_retries=retry))
        while True:
            response = session.get(
                CHOKEPOINT_URL,
                params={
                    "where": f"portid IN ({ids}) AND year >= 2025",
                    "outFields": "date,portid,portname,n_dry_bulk",
                    "orderByFields": "ObjectId",
                    "resultOffset": offset,
                    "resultRecordCount": 1000,
                    "f": "json",
                },
                timeout=(10, 60),
            )
            response.raise_for_status()
            payload = response.json()
            if "error" in payload:
                raise ValueError(f"PortWatch returned an error: {payload['error']}")
            if "features" not in payload:
                raise ValueError("PortWatch did not return the expected route data.")
            batch = [feature["attributes"] for feature in payload["features"]]
            rows.extend(batch)
            if len(batch) < 1000:
                break
            offset += 1000
    if not rows:
        raise ValueError("PortWatch returned no shipping route data.")
    return pd.DataFrame(rows)


def route_weekly_averages(daily: pd.DataFrame) -> pd.DataFrame:
    """Sum complete weeks per route, then average four weeks of ship counts."""
    data = daily.copy()
    data["date"] = pd.to_datetime(data["date"], errors="raise").dt.normalize()
    data["n_dry_bulk"] = pd.to_numeric(data["n_dry_bulk"], errors="raise")
    missing = set(ROUTES) - set(data["portid"])
    if missing:
        names = ", ".join(ROUTES[route] for route in sorted(missing))
        raise ValueError(f"PortWatch data is missing these routes: {names}.")
    if data["date"].isna().any() or data.duplicated(["date", "portid"]).any():
        raise ValueError("PortWatch returned missing dates or duplicate route observations.")

    # Use a shared coverage date so each route is compared over the same weeks.
    last_day = data.groupby("portid")["date"].max().min()
    last_sunday = last_day - pd.Timedelta(days=(last_day.weekday() + 1) % 7)
    data = data[data["date"] <= last_sunday]
    weekly = data.groupby(
        [pd.Grouper(key="date", freq="W-SUN"), "portid"]
    )["n_dry_bulk"].agg(["sum", "count"])
    weekly.loc[weekly["count"] != 7, "sum"] = float("nan")
    ships = weekly["sum"].unstack("portid").reindex(columns=list(ROUTES))
    if ships.empty:
        raise ValueError("No complete weeks of shipping route data are available.")
    calendar = pd.date_range(ships.index.min(), last_sunday, freq="W-SUN")
    average = ships.reindex(calendar).rolling(4, min_periods=4).mean()
    valid = average.dropna(how="any")
    if valid.empty:
        raise ValueError("Four consecutive complete weeks of route data are needed.")
    return average.loc[:valid.index[-1]]


def show_route(name: str, average: pd.Series) -> None:
    ui.cards([reading_card(name, average, unit="ships", decimals=0)])
    ui.chart(comparison_chart(average, name), unit="ships", decimals=0)
    if average.shift(52).tail(26).isna().any():
        ui.caption("Year-earlier comparisons are shown only where history is available.")


def show_shipping_routes() -> None:
    try:
        with st.spinner("Loading daily shipping route data from IMF PortWatch…"):
            average = route_weekly_averages(download_shipping_routes())
    except (requests.RequestException, ValueError, KeyError, TypeError) as error:
        ui.section("routes", 4, "Shipping routes", "Shipping routes")
        st.error(f"Unable to load shipping route data. {error}")
        if st.button("Retry shipping routes"):
            download_shipping_routes.clear()
            st.rerun()
        return
    _, yoy, wow = reading(average["chokepoint7"])
    ui.section(
        "routes", 4, "Shipping routes",
        ui.finding("Cape of Good Hope transits", yoy, wow),
        f"Dry bulk ships per week · Data to {average.index[-1]:%d %B %Y}",
    )
    for column, (route, name) in zip(st.columns(3), ROUTES.items()):
        with column:
            show_route(name, average[route])
    ui.caption(
        "Dry bulk ships passing each route per week. Longer routes tie up ships for "
        "more days, so a shift from Suez or Panama to the Cape of Good Hope "
        "effectively reduces the available fleet and tends to support freight rates."
    )


def show_coal_exports() -> None:
    try:
        with st.spinner("Loading daily Hay Point exports from IMF PortWatch…"):
            average = coal_weekly_averages(download_coal_exports())
    except (requests.RequestException, ValueError, KeyError, TypeError) as error:
        ui.section("coal", 2, "Steelmaking coal", "Steelmaking coal exports")
        st.error(f"Unable to load steelmaking coal exports. {error}")
        if st.button("Retry coal exports"):
            download_coal_exports.clear()
            st.rerun()
        return
    _, yoy, wow = reading(average)
    ui.section(
        "coal", 2, "Steelmaking coal",
        ui.finding("Hay Point coal exports", yoy, wow),
        f"Hay Point, Queensland, Australia · Data to {average.index[-1]:%d %B %Y}",
    )
    numbers, chart = ui.split()
    with numbers:
        ui.cards([reading_card("Hay Point", average)])
    with chart:
        ui.chart(comparison_chart(average, "Hay Point coal"), unit="Mt")
    ui.caption(
        "Hay Point ships almost entirely steelmaking (coking) coal, which goes into "
        "blast furnaces alongside iron ore. Comparing it with iron ore shows whether "
        "steelmakers are buying both inputs together or shifting their mix."
    )
    if average.shift(52).tail(26).isna().any():
        ui.caption("Year-earlier comparisons are shown only where history is available.")


def glance_cards(average: pd.DataFrame) -> list[str]:
    """Build presentation cards from the existing cached section calculations."""
    cards = [reading_card("Pilbara iron ore", average["Pilbara"])]
    for label, loader in [
        ("Hay Point coal", lambda: coal_weekly_averages(download_coal_exports())),
        ("China imports", lambda: china_weekly_averages(download_china_imports())),
    ]:
        try:
            cards.append(reading_card(label, loader()))
        except (requests.RequestException, ValueError, KeyError, TypeError):
            cards.append(ui.card(label, None, "Mt"))
    try:
        routes = route_weekly_averages(download_shipping_routes())
        cards.append(reading_card(
            "Panama transits", routes["chokepoint2"], unit="ships", decimals=0,
        ))
    except (requests.RequestException, ValueError, KeyError, TypeError):
        cards.append(ui.card("Panama transits", None, "ships", decimals=0))
    return cards


def main() -> None:
    try:
        with st.spinner("Downloading daily port data from IMF PortWatch…"):
            average, last_day = weekly_averages(download_data())
    except (requests.RequestException, ValueError, KeyError, TypeError) as error:
        st.error(f"Unable to load port data. {error}")
        if st.button("Try again"):
            download_data.clear()
            st.rerun()
        ui.footer(FOOTER)
        st.stop()

    latest = average.index[-1]
    try:
        routes_to = route_weekly_averages(download_shipping_routes()).index[-1]
    except (requests.RequestException, ValueError, KeyError, TypeError):
        routes_to = None  # The routes section displays its own error and retry control.
    ui.masthead(latest, [
        ("iron-ore", "Iron ore"), ("coal", "Steelmaking coal"),
        ("china", "China imports"), ("routes", "Shipping routes"),
    ], routes_to=routes_to)
    with st.spinner("Preparing this week's readings…"):
        ui.glance(glance_cards(average))
    _, yoy, wow = reading(average["Pilbara"])
    ui.section(
        "iron-ore", 1, "Iron ore",
        ui.finding("Pilbara iron ore exports", yoy, wow),
        "Pilbara and Brazil · Million tonnes per week · Four-week averages",
    )
    for column, group in zip(st.columns(2), ["Pilbara", "Brazil"]):
        with column:
            show_group(group, average[group])
    ui.caption(
        f"Daily data available through {last_day:%d %B %Y}. "
        "Incomplete weeks are excluded. Downloads are cached for 12 hours."
    )
    show_coal_exports()
    show_china_imports()
    show_shipping_routes()
    ui.footer(FOOTER)


if __name__ == "__main__":
    main()
