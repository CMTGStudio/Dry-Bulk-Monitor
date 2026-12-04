"""Weekly iron ore export indicators from IMF PortWatch."""


import pandas as pd
import requests
import streamlit as st

import dbm_style as ui
import data as monitor_data
from charts import comparison_chart
from content import CHAIN, CHINA_CAPTION, COAL_CAPTION, FOOTER, IRON_CAPTION, IRON_DEK, ROUTES_CAPTION
from market_view import load_market_view
from data import (
    PORTS, ROUTES, china_weekly_averages, percent_change, reading,
    route_weekly_averages, weekly_averages, weekly_comparison,
)

# Configure the page before any Streamlit rendering or cache registration.
ui.page_config()
ui.setup()

# Keep Streamlit's original 12-hour cache around the shared pure downloads.
download_data = st.cache_data(ttl=43200, show_spinner=False)(monitor_data.download_data)
download_china_imports = st.cache_data(ttl=43200, show_spinner=False)(monitor_data.download_china_imports)
download_shipping_routes = st.cache_data(ttl=43200, show_spinner=False)(monitor_data.download_shipping_routes)

from coal_data import coal_weekly_averages, download_coal_exports



def reading_card(label: str, average: pd.Series, unit="Mt", decimals=1) -> str:
    latest, yoy, wow = reading(average)
    return ui.card(label, latest, unit, yoy=yoy, wow=wow, decimals=decimals)


def show_group(group: str, average: pd.Series) -> None:
    ui.cards([reading_card(group, average)])
    ui.chart(comparison_chart(average, group), unit="Mt")
    ports = [name for name, region in PORTS.values() if region == group]
    ui.caption(" · ".join(ports))
    if average.shift(52).tail(26).isna().any():
        ui.caption("Year-earlier comparisons are shown only where history is available.")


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
    ui.caption(CHINA_CAPTION)
    if average.shift(52).tail(26).isna().any():
        ui.caption("Year-earlier comparisons are shown only where history is available.")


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
    ui.caption(ROUTES_CAPTION)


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
    ui.caption(COAL_CAPTION)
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
    ui.masthead(latest, CHAIN, routes_to=routes_to)
    try:
        ui.market_view(load_market_view())
    except ValueError as error:
        st.error(f"Unable to load market_view.json: {error}")
    with st.spinner("Preparing this week's readings…"):
        ui.glance(glance_cards(average))
    _, yoy, wow = reading(average["Pilbara"])
    ui.section(
        "iron-ore", 1, "Iron ore",
        ui.finding("Pilbara iron ore exports", yoy, wow),
        IRON_DEK,
    )
    for column, group in zip(st.columns(2), ["Pilbara", "Brazil"]):
        with column:
            show_group(group, average[group])
    ui.caption(IRON_CAPTION)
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
