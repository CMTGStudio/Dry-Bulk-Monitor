"""Shared PortWatch downloads and calculations, independent of Streamlit."""

from datetime import date, datetime, timezone
import json
import re
import sys
import time

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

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
CHOKEPOINT_URL = (
    "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/"
    "Daily_Chokepoints_Data/FeatureServer/0/query"
)
ROUTES = {
    "chokepoint7": "Cape of Good Hope",
    "chokepoint1": "Suez",
    "chokepoint2": "Panama",
}


# PortWatch runs on a shared ArcGIS quota and answers "Too many requests" when it is
# busy, either as HTTP 429 or inside a normal 200 response ({"error": {"code": 429}}).
# While PortWatch rewrites a layer for its weekly release, the layer can briefly answer
# anonymous requests with 499 "Token Required" (seen 15 Dec 2026); that is retried too.
RATE_LIMIT_ATTEMPTS = 5
RATE_LIMIT_DEFAULT_WAIT = 60   # seconds, when PortWatch gives no retry-after time
RATE_LIMIT_MAX_WAIT = 120      # never sleep longer than this per attempt
# Tuesday is PortWatch's release day, and the new week only reaches the site when a build
# gets every request through; the quota can stay exceeded on and off for hours (14 to 15
# and 21 Dec 2026). So on Tuesdays (UTC) a build keeps retrying for up to this many
# seconds of waiting in all, shared by its requests, instead of 5 attempts per request.
# The site build job's timeout (25 minutes) leaves room for it and the fallback build.
TUESDAY_WAIT_BUDGET = 15 * 60


class WaitBudget:
    """Seconds of retry waiting one build has left, shared by all its PortWatch requests."""

    def __init__(self, seconds: float):
        self.left = float(seconds)


_budget: WaitBudget | None = None


def start_retry_budget(today: date | None = None) -> WaitBudget | None:
    """Call once at the start of a build: on Tuesdays (UTC) its requests share a wait
    budget of TUESDAY_WAIT_BUDGET; on other days each request gets RATE_LIMIT_ATTEMPTS."""
    global _budget
    today = today or datetime.now(timezone.utc).date()
    _budget = WaitBudget(TUESDAY_WAIT_BUDGET) if today.weekday() == 1 else None
    return _budget


class PortWatchRetriesExhausted(RuntimeError):
    """PortWatch kept answering with an error that is normally temporary."""


class PortWatchRateLimited(PortWatchRetriesExhausted):
    """PortWatch kept answering "Too many requests"."""


class PortWatchTokenRequired(PortWatchRetriesExhausted):
    """PortWatch kept answering 499 "Token Required"."""


def _session() -> requests.Session:
    """A session that retries brief server errors; rate limits and 499s are handled below."""
    session = requests.Session()
    retry = Retry(total=2, backoff_factor=1, status_forcelist=[502, 503, 504])
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def _error_text(error) -> str:
    if isinstance(error, dict):
        parts = [error.get("message", ""), *(error.get("details") or [])]
        return " ".join(str(part) for part in parts).lower()
    return "" if error is None else str(error).lower()


def _rate_limit_error(error) -> bool:
    if isinstance(error, dict) and error.get("code") == 429:
        return True
    return "too many requests" in _error_text(error)


def _token_required_error(error) -> bool:
    if isinstance(error, dict) and error.get("code") == 499:
        return True
    return "token required" in _error_text(error)


def _retryable_cause(status: int, error) -> str | None:
    """Which temporary PortWatch error this is, for the log; None if it is not one."""
    if status == 429 or _rate_limit_error(error):
        return '429 "Too many requests"'
    if status == 499 or _token_required_error(error):
        return '499 "Token Required"'
    return None


def _retry_after(response, error) -> float:
    """Seconds PortWatch asked us to wait: the Retry-After header, else "Retry after
    N sec" in the error text, else the default. Capped at RATE_LIMIT_MAX_WAIT."""
    wait = None
    header = response.headers.get("Retry-After")
    if header:
        try:
            wait = float(header)
        except ValueError:
            pass
    if wait is None and error is not None:
        match = re.search(r"retry after (\d+(?:\.\d+)?)\s*s", json.dumps(error), re.IGNORECASE)
        if match:
            wait = float(match.group(1))
    if wait is None or wait < 0:
        wait = RATE_LIMIT_DEFAULT_WAIT
    return min(wait, RATE_LIMIT_MAX_WAIT)


def portwatch_query(session, url: str, params: dict, sleep=None) -> dict:
    """GET one PortWatch page. Waits and retries when PortWatch says "Too many
    requests" or 499 "Token Required" (up to RATE_LIMIT_ATTEMPTS attempts, or on a
    Tuesday while the build's wait budget lasts; logging the cause of each retry),
    raises on any other error."""
    sleep = sleep or time.sleep
    budget = _budget
    waited, attempt = 0.0, 0
    while True:
        attempt += 1
        response = session.get(url, params=params, timeout=(10, 60))
        error = None
        if response.status_code not in (429, 499):
            response.raise_for_status()
            payload = response.json()
            error = payload.get("error")
            if error is None:
                return payload
        cause = _retryable_cause(response.status_code, error)
        if cause is None:
            raise ValueError(f"PortWatch returned an error: {error}")
        wait = _retry_after(response, error)
        if budget is None:
            if attempt == RATE_LIMIT_ATTEMPTS:
                break
            next_attempt = f"{attempt + 1} of {RATE_LIMIT_ATTEMPTS}"
        else:
            if wait > budget.left:
                break
            budget.left -= wait
            next_attempt = f"{attempt + 1} (Tuesday: {budget.left:g}s of retry waiting left)"
        print(
            f"PortWatch error {cause}; waiting {wait:g}s before attempt {next_attempt}.",
            file=sys.stderr, flush=True,
        )
        sleep(wait)
        waited += wait
    tries = f"{attempt} attempt" + ("" if attempt == 1 else "s")
    gave_up = f"gave up after {tries} and {waited:g} seconds of waiting."
    if cause.startswith("499"):
        raise PortWatchTokenRequired(
            f"PortWatch answered 499 \"Token Required\": {gave_up} This usually means "
            "PortWatch is rewriting the layer for its weekly release; run the build again "
            "later. If it persists, check that the layer is still public."
        )
    raise PortWatchRateLimited(
        f"PortWatch is rate-limiting requests (\"Too many requests\"): {gave_up} Its quota "
        "is shared with other users; run the build again in a few minutes."
    )


def download_data() -> pd.DataFrame:
    """Download all six ports since January 2025 in pages of 1,000."""
    ids = ",".join(f"'{port}'" for port in PORTS)
    rows, offset = [], 0
    with _session() as session:
        while True:
            payload = portwatch_query(
                session,
                URL,
                {
                    "where": f"portid IN ({ids}) AND year >= 2025",
                    "outFields": "date,portid,export_dry_bulk,portcalls_dry_bulk",
                    "orderByFields": "ObjectId",
                    "resultOffset": offset,
                    "resultRecordCount": 1000,
                    "f": "json",
                },
            )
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


def download_china_imports() -> pd.DataFrame:
    """Ask PortWatch for daily country totals, rather than individual ports."""
    rows, offset = [], 0
    statistics = [{
        "statisticType": "sum",
        "onStatisticField": "import_dry_bulk",
        "outStatisticFieldName": "imports",
    }]
    with _session() as session:
        while True:
            payload = portwatch_query(
                session,
                URL,
                {
                    "where": "ISO3='CHN' AND year >= 2025",
                    "outStatistics": json.dumps(statistics),
                    "groupByFieldsForStatistics": "date",
                    "orderByFields": "date",
                    "resultOffset": offset,
                    "resultRecordCount": 1000,
                    "f": "json",
                },
            )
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


def download_shipping_routes() -> pd.DataFrame:
    """Download daily dry bulk ship counts for the three chokepoints."""
    ids = ",".join(f"'{route}'" for route in ROUTES)
    rows, offset = [], 0
    with _session() as session:
        while True:
            payload = portwatch_query(
                session,
                CHOKEPOINT_URL,
                {
                    "where": f"portid IN ({ids}) AND year >= 2025",
                    "outFields": "date,portid,portname,n_dry_bulk",
                    "orderByFields": "ObjectId",
                    "resultOffset": offset,
                    "resultRecordCount": 1000,
                    "f": "json",
                },
            )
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


def download_coal_exports() -> pd.DataFrame:
    """Download Hay Point daily exports in pages of 1,000 rows."""
    rows, offset = [], 0
    with _session() as session:
        while True:
            payload = portwatch_query(
                session,
                URL,
                {
                    "where": "portid='port458' AND year >= 2025",
                    "outFields": "date,portid,export_dry_bulk",
                    "orderByFields": "ObjectId",
                    "resultOffset": offset,
                    "resultRecordCount": 1000,
                    "f": "json",
                },
            )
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
