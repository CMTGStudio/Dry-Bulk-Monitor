"""Daily Hay Point exports and complete-week averages for the coal section."""

import pandas as pd
import requests
import streamlit as st
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

URL = (
    "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/"
    "Daily_Ports_Data/FeatureServer/0/query"
)


@st.cache_data(ttl=43200, show_spinner=False)
def download_coal_exports() -> pd.DataFrame:
    """Download Hay Point daily exports in pages of 1,000 rows."""
    rows, offset = [], 0
    retry = Retry(total=2, backoff_factor=1, status_forcelist=[429, 502, 503, 504])
    with requests.Session() as session:
        session.mount("https://", HTTPAdapter(max_retries=retry))
        while True:
            response = session.get(
                URL,
                params={
                    "where": "portid='port458' AND year >= 2025",
                    "outFields": "date,portid,export_dry_bulk",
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
                raise ValueError("PortWatch did not return the expected Hay Point data.")
            batch = [feature["attributes"] for feature in payload["features"]]
            rows.extend(batch)
            if len(batch) < 1000:
                break
            offset += 1000
    if not rows:
        raise ValueError("PortWatch returned no Hay Point exports.")
    return pd.DataFrame(rows)


def coal_weekly_averages(daily: pd.DataFrame) -> pd.Series:
    """Sum complete Monday–Sunday weeks and average four weeks, in Mt."""
    data = daily.copy()
    if data.empty or not data["portid"].eq("port458").all():
        raise ValueError("Expected daily export data for Hay Point only.")
    data["date"] = pd.to_datetime(data["date"], errors="raise").dt.normalize()
    data["export_dry_bulk"] = pd.to_numeric(data["export_dry_bulk"], errors="raise")
    if data["date"].isna().any() or data["date"].duplicated().any():
        raise ValueError("PortWatch returned missing dates or duplicate Hay Point data.")
    last_day = data["date"].max()
    last_sunday = last_day - pd.Timedelta(days=(last_day.weekday() + 1) % 7)
    data = data[data["date"] <= last_sunday]
    weekly = (
        data.set_index("date")["export_dry_bulk"]
        .resample("W-SUN").agg(["sum", "count"])
    )
    weekly.loc[weekly["count"] != 7, "sum"] = float("nan")
    average = (weekly["sum"] / 1_000_000).rolling(4, min_periods=4).mean()
    valid = average.dropna()
    if valid.empty:
        raise ValueError("Four consecutive complete weeks of Hay Point data are needed.")
    return average.loc[:valid.index[-1]]
