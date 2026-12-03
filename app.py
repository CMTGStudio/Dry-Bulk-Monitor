"""Weekly iron ore export indicators from IMF PortWatch."""

import json

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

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


def show_group(group: str, average: pd.Series) -> None:
    st.subheader(group)
    ports = [name for name, region in PORTS.values() if region == group]
    st.caption(" · ".join(ports))
    latest = average.iloc[-1]
    earlier = average.shift(52)
    metrics = st.columns(3)
    metrics[0].metric("4-week avg per week", f"{latest:.1f} Mt")
    metrics[1].metric("Vs a year earlier", percent_change(latest, earlier.iloc[-1]))
    metrics[2].metric("Vs previous week", percent_change(latest, average.iloc[-2]))

    # Align the year-earlier line to this year's week-ending dates.
    recent = average.tail(26)
    prior = earlier.reindex(recent.index)
    figure = go.Figure()
    figure.add_trace(go.Scatter(
        x=recent.index, y=recent, name="This year", mode="lines",
        line={"color": "#1F74AD", "width": 3},
        hovertemplate="%{x|%d %b %Y}<br>%{y:.2f} Mt/week<extra>This year</extra>",
    ))
    figure.add_trace(go.Scatter(
        x=prior.index, y=prior, name="A year earlier", mode="lines",
        line={"color": "#979797", "width": 2, "dash": "dash"},
        customdata=(prior.index - pd.Timedelta(weeks=52)).strftime("%d %b %Y"),
        hovertemplate=(
            "%{customdata}<br>%{y:.2f} Mt/week<extra>A year earlier</extra>"
        ),
    ))
    figure.update_layout(
        template="plotly_white", height=360,
        margin={"l": 0, "r": 12, "t": 15, "b": 0},
        legend={"orientation": "h", "y": 1.13, "x": 0},
        yaxis_title="Million tonnes per week",
        xaxis={"title": None, "type": "date", "tickformat": "%d %b"},
        hovermode="x unified",
    )
    st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})
    if prior.isna().any():
        st.caption("Year-earlier comparisons are shown only where history is available.")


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
    st.header("China dry bulk imports")
    try:
        with st.spinner("Loading daily China import totals from IMF PortWatch…"):
            average = china_weekly_averages(download_china_imports())
    except (requests.RequestException, ValueError, KeyError, TypeError) as error:
        st.error(f"Unable to load China import data. {error}")
        if st.button("Retry China imports"):
            download_china_imports.clear()
            st.rerun()
        return

    st.caption(
        f"Data to {average.index[-1]:%d %B %Y} · Four-week rolling averages · "
        "Monday-to-Sunday weeks · Last 26 weeks"
    )
    latest = average.iloc[-1]
    earlier = average.shift(52)
    metrics = st.columns(3)
    metrics[0].metric("4-week avg per week", f"{latest:.1f} Mt")
    metrics[1].metric("Vs a year earlier", percent_change(latest, earlier.iloc[-1]))
    metrics[2].metric("Vs previous week", percent_change(latest, average.iloc[-2]))

    recent = average.tail(26)
    prior = earlier.reindex(recent.index)
    figure = go.Figure()
    figure.add_trace(go.Scatter(
        x=recent.index, y=recent, name="This year", mode="lines",
        line={"color": "#1F74AD", "width": 3},
        hovertemplate="%{x|%d %b %Y}<br>%{y:.2f} Mt/week<extra>This year</extra>",
    ))
    figure.add_trace(go.Scatter(
        x=prior.index, y=prior, name="A year earlier", mode="lines",
        line={"color": "#979797", "width": 2, "dash": "dash"},
        customdata=(prior.index - pd.Timedelta(weeks=52)).strftime("%d %b %Y"),
        hovertemplate="%{customdata}<br>%{y:.2f} Mt/week<extra>A year earlier</extra>",
    ))
    figure.update_layout(
        template="plotly_white", height=360,
        margin={"l": 0, "r": 12, "t": 15, "b": 0},
        legend={"orientation": "h", "y": 1.13, "x": 0},
        yaxis_title="Million tonnes per week",
        xaxis={"title": None, "type": "date", "tickformat": "%d %b"},
        hovermode="x unified",
    )
    st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})
    st.caption(
        "All dry bulk cargoes (iron ore, coal, grain, bauxite and more) arriving at "
        "Chinese ports. PortWatch overstates recent falls: in October 2026 it shows "
        "imports down about 9% on a year earlier, while China customs data shows iron "
        "ore down 5.1% and coal down 5.5%. Read it for direction, not exact size."
    )
    if prior.isna().any():
        st.caption("Year-earlier comparisons are shown only where history is available.")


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
    st.subheader(name)
    latest = average.iloc[-1]
    earlier = average.shift(52)
    metrics = st.columns(3)
    metrics[0].metric("Ships per week (4-week avg)", f"{latest:,.0f}")
    metrics[1].metric("Vs a year earlier", percent_change(latest, earlier.iloc[-1]))
    metrics[2].metric("Vs previous week", percent_change(latest, average.iloc[-2]))

    recent = average.tail(26)
    prior = earlier.reindex(recent.index)
    figure = go.Figure()
    figure.add_trace(go.Scatter(
        x=recent.index, y=recent, name="This year", mode="lines",
        line={"color": "#1F74AD", "width": 3},
        hovertemplate="%{x|%d %b %Y}<br>%{y:,.0f} ships/week<extra>This year</extra>",
    ))
    figure.add_trace(go.Scatter(
        x=prior.index, y=prior, name="A year earlier", mode="lines",
        line={"color": "#979797", "width": 2, "dash": "dash"},
        customdata=(prior.index - pd.Timedelta(weeks=52)).strftime("%d %b %Y"),
        hovertemplate="%{customdata}<br>%{y:,.0f} ships/week<extra>A year earlier</extra>",
    ))
    figure.update_layout(
        template="plotly_white", height=360,
        margin={"l": 0, "r": 12, "t": 15, "b": 0},
        legend={"orientation": "h", "y": 1.13, "x": 0},
        yaxis_title="Ships per week",
        xaxis={"title": None, "type": "date", "tickformat": "%d %b"},
        hovermode="x unified",
    )
    st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})
    if prior.isna().any():
        st.caption("Year-earlier comparisons are shown only where history is available.")


def show_shipping_routes() -> None:
    st.header("Shipping routes")
    try:
        with st.spinner("Loading daily shipping route data from IMF PortWatch…"):
            average = route_weekly_averages(download_shipping_routes())
    except (requests.RequestException, ValueError, KeyError, TypeError) as error:
        st.error(f"Unable to load shipping route data. {error}")
        if st.button("Retry shipping routes"):
            download_shipping_routes.clear()
            st.rerun()
        return
    st.caption(
        f"Data to {average.index[-1]:%d %B %Y} · Four-week rolling averages · "
        "Monday-to-Sunday weeks · Last 26 weeks"
    )
    for column, (route, name) in zip(st.columns(3), ROUTES.items()):
        with column:
            show_route(name, average[route])
    st.caption(
        "Dry bulk ships passing each route per week. Longer routes tie up ships for "
        "more days, so a shift from Suez or Panama to the Cape of Good Hope "
        "effectively reduces the available fleet and tends to support freight rates."
    )


def show_coal_exports() -> None:
    st.header("Steelmaking coal exports")
    try:
        with st.spinner("Loading daily Hay Point exports from IMF PortWatch…"):
            average = coal_weekly_averages(download_coal_exports())
    except (requests.RequestException, ValueError, KeyError, TypeError) as error:
        st.error(f"Unable to load steelmaking coal exports. {error}")
        if st.button("Retry coal exports"):
            download_coal_exports.clear()
            st.rerun()
        return
    st.caption(
        f"Hay Point, Queensland, Australia · Data to {average.index[-1]:%d %B %Y} · "
        "Four-week rolling averages · Monday-to-Sunday weeks · Last 26 weeks"
    )
    latest = average.iloc[-1]
    earlier = average.shift(52)
    metrics = st.columns(3)
    metrics[0].metric("4-week avg per week", f"{latest:.1f} Mt")
    metrics[1].metric("Vs a year earlier", percent_change(latest, earlier.iloc[-1]))
    metrics[2].metric("Vs previous week", percent_change(latest, average.iloc[-2]))

    recent = average.tail(26)
    prior = earlier.reindex(recent.index)
    figure = go.Figure()
    figure.add_trace(go.Scatter(
        x=recent.index, y=recent, name="This year", mode="lines",
        line={"color": "#1F74AD", "width": 3},
        hovertemplate="%{x|%d %b %Y}<br>%{y:.2f} Mt/week<extra>This year</extra>",
    ))
    figure.add_trace(go.Scatter(
        x=prior.index, y=prior, name="A year earlier", mode="lines",
        line={"color": "#979797", "width": 2, "dash": "dash"},
        customdata=(prior.index - pd.Timedelta(weeks=52)).strftime("%d %b %Y"),
        hovertemplate="%{customdata}<br>%{y:.2f} Mt/week<extra>A year earlier</extra>",
    ))
    figure.update_layout(
        template="plotly_white", height=360,
        margin={"l": 0, "r": 12, "t": 15, "b": 0},
        legend={"orientation": "h", "y": 1.13, "x": 0},
        yaxis_title="Million tonnes per week",
        xaxis={"title": None, "type": "date", "tickformat": "%d %b"},
        hovermode="x unified",
    )
    st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})
    st.caption(
        "Hay Point ships almost entirely steelmaking (coking) coal, which goes into "
        "blast furnaces alongside iron ore. Comparing it with iron ore shows whether "
        "steelmakers are buying both inputs together or shifting their mix."
    )
    if prior.isna().any():
        st.caption("Year-earlier comparisons are shown only where history is available.")


def main() -> None:
    st.set_page_config(page_title="Dry Bulk Monitor", layout="wide")
    st.title("Dry Bulk Monitor")
    st.write("Weekly port data on the dry bulk market")
    try:
        with st.spinner("Downloading daily port data from IMF PortWatch…"):
            average, last_day = weekly_averages(download_data())
    except (requests.RequestException, ValueError, KeyError, TypeError) as error:
        st.error(f"Unable to load port data. {error}")
        if st.button("Try again"):
            download_data.clear()
            st.rerun()
        st.caption(FOOTER)
        st.stop()

    latest = average.index[-1]
    st.caption(f"Data to {latest:%d %B %Y}")
    st.header("Iron ore exports")
    st.caption(
        "Four-week rolling averages · Monday-to-Sunday weeks · Last 26 weeks"
    )
    for column, group in zip(st.columns(2), ["Pilbara", "Brazil"]):
        with column:
            show_group(group, average[group])
    st.caption(
        f"Daily data available through {last_day:%d %B %Y}. "
        "Incomplete weeks are excluded. Downloads are cached for 12 hours."
    )
    st.divider()
    show_coal_exports()
    st.divider()
    show_china_imports()
    st.divider()
    show_shipping_routes()
    st.divider()
    st.caption(FOOTER)


if __name__ == "__main__":
    main()
