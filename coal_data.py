"""Streamlit cache adapter for the shared Hay Point data functions."""

import streamlit as st

from data import URL, coal_weekly_averages
from data import download_coal_exports as _download_coal_exports

download_coal_exports = st.cache_data(ttl=43200, show_spinner=False)(_download_coal_exports)
