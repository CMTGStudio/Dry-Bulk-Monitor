"""The same comparison figure for Streamlit and the static HTML builder."""

import pandas as pd
import plotly.graph_objects as go

from data import weekly_comparison
from site_data import CHART_WINDOW_DAYS, YEAR_SHIFT_DAYS, trailing_comparison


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
        f"[Dry Cargo Ledger] {label} | This year: {endpoint(recent)} | "
        f"A year earlier (plotted date): {endpoint(prior)}",
        flush=True,
    )
    return figure


def trailing_comparison_chart(average: pd.Series, label: str) -> go.Figure:
    """Plot daily rolling 28-day weekly rate and the same series shifted 364 days."""
    comparison = trailing_comparison(average).tail(CHART_WINDOW_DAYS)
    recent = comparison["current"]
    prior = comparison["earlier"]
    dates = comparison.index.strftime("%Y-%m-%d").tolist()
    figure = go.Figure()
    figure.add_trace(go.Scatter(
        x=dates, y=recent.tolist(), name="This year", mode="lines", connectgaps=False,
    ))
    figure.add_trace(go.Scatter(
        x=dates, y=prior.tolist(), name="A year earlier", mode="lines",
        connectgaps=False,
        line={"dash": "dash"},
        customdata=(prior.index - pd.Timedelta(days=YEAR_SHIFT_DAYS)).strftime("%d %b %Y"),
    ))
    return figure
