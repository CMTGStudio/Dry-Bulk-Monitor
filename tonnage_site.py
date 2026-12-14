"""Tonnage Watch on the site: read the latest Panama snapshot and render its section.

The snapshot comes from the tonnage-data branch (written by tonnage_watch.py every
30 minutes). Only an allow-list of counts and timestamps is read from it, so no ship
names, MMSI numbers or positions can reach the page, even if one appeared in the file.
"""

from datetime import datetime, timezone
from html import escape
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
DATA_BRANCH = "tonnage-data"
SNAPSHOT_PATH = "panama/latest.json"
CREDIT = (
    "Contains information from the Open Waters AIS volunteer database. "
    "Data: AISHub contributors."
)
SOURCE_URL = "https://openwaters.io/ais/"
ZONES = (
    ("pacific", "Pacific side"),
    ("canal", "Canal and Gatun Lake"),
    ("atlantic", "Atlantic side"),
)
# Must match tonnage_watch.COUNT_KEYS (checked by a test).
COUNT_KEYS = (
    "vessels", "vessels_waiting",
    "bulk_carriers_estimated", "bulk_carriers_estimated_waiting",
    "unclassified", "unclassified_waiting",
)
STALE_AFTER_HOURS = 12


def read_snapshot_text() -> str | None:
    """The latest snapshot as text, or None. TONNAGE_SNAPSHOT_FILE overrides (local use)."""
    override = os.environ.get("TONNAGE_SNAPSHOT_FILE")
    if override:
        return Path(override).read_text()
    try:
        subprocess.run(
            ["git", "fetch", "--quiet", "origin",
             f"+refs/heads/{DATA_BRANCH}:refs/remotes/origin/{DATA_BRANCH}"],
            cwd=ROOT, check=True, capture_output=True, text=True, timeout=60,
        )
        return subprocess.run(
            ["git", "show", f"origin/{DATA_BRANCH}:{SNAPSHOT_PATH}"],
            cwd=ROOT, check=True, capture_output=True, text=True, timeout=30,
        ).stdout
    except (OSError, subprocess.SubprocessError) as error:
        print(f"Tonnage watch: no snapshot read ({error}).", flush=True)
        return None


def _counts(block) -> dict | None:
    if not isinstance(block, dict):
        return None
    counts = {}
    for key in COUNT_KEYS:
        value = block.get(key)
        if type(value) is not int or value < 0:
            return None
        counts[key] = value
    return counts


def sanitise(snapshot) -> dict | None:
    """Keep only counts and timestamps from a schema-1 snapshot; None if malformed."""
    if not isinstance(snapshot, dict) or snapshot.get("schema_version") != 1:
        return None
    try:
        taken = datetime.fromisoformat(str(snapshot["taken_at_utc"]).replace("Z", "+00:00"))
        minutes = float(snapshot["listened_minutes"])
    except (KeyError, TypeError, ValueError):
        return None
    if taken.tzinfo is None:
        return None
    by_zone = snapshot.get("by_zone")
    zones = {key: _counts(by_zone.get(key)) if isinstance(by_zone, dict) else None for key, _ in ZONES}
    totals = _counts(snapshot.get("totals"))
    if totals is None or any(value is None for value in zones.values()):
        return None
    rule = snapshot.get("bulker_rule")
    return {
        "taken_at_utc": taken.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "listened_minutes": round(minutes, 1),
        "bulker_rule_version": rule.get("version") if isinstance(rule, dict) and type(rule.get("version")) is int else None,
        "totals": totals,
        "by_zone": zones,
        "source": SOURCE_URL,
        "credit": CREDIT,
    }


def load_snapshot() -> dict | None:
    text = read_snapshot_text()
    if text is None:
        return None
    try:
        snapshot = sanitise(json.loads(text))
    except json.JSONDecodeError:
        snapshot = None
    if snapshot is None:
        print("Tonnage watch: the latest snapshot was not in the expected format.", flush=True)
    return snapshot


def _when(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def headline(snapshot) -> str:
    if snapshot is None:
        return "Panama bulker queue"
    waiting = snapshot["totals"]["bulk_carriers_estimated_waiting"]
    noun = "bulk carrier" if waiting == 1 else "bulk carriers"
    return f"{waiting} {noun} (estimated) waiting at the Panama Canal"


def dek(snapshot) -> str:
    if snapshot is None:
        return "Panama Canal approaches · Live AIS"
    taken = _when(snapshot["taken_at_utc"])
    return (
        f"Panama Canal approaches · Live AIS snapshot, {taken.day} {taken:%b %Y} at "
        f"{taken:%H:%M} UTC · {snapshot['listened_minutes']:g}-minute listen"
    )


def _card(label, waiting, heard):
    return (
        f'<div class="dbm-card"><div class="dbm-card-l">{escape(label)}</div>'
        f'<div class="dbm-card-v">{waiting:,}<small>waiting</small></div>'
        f'<div class="dbm-card-d">{heard:,} <span>heard in all</span></div></div>'
    )


def _cell(counts, kind):
    return f'{counts[kind + "_waiting"]:,} <span>/ {counts[kind]:,}</span>'


def body_html(snapshot, built_at: datetime) -> str:
    """Cards, zone table and notes for the section (the header is added by the page)."""
    if snapshot is None:
        return (
            '<div class="dbm-cap">No Tonnage Watch snapshot was available when this page '
            "was built. It returns at the next rebuild.</div>"
        )
    totals = snapshot["totals"]
    cards = (
        '<div class="dbm-cards fit dbm-tonnage-cards">'
        + _card("Bulk carriers (estimated)", totals["bulk_carriers_estimated_waiting"], totals["bulk_carriers_estimated"])
        + _card("Unclassified", totals["unclassified_waiting"], totals["unclassified"])
        + _card("All vessels", totals["vessels_waiting"], totals["vessels"])
        + "</div>"
    )
    rows = "".join(
        f'<tr><td>{escape(label)}</td><td>{_cell(snapshot["by_zone"][key], "bulk_carriers_estimated")}</td>'
        f'<td>{_cell(snapshot["by_zone"][key], "unclassified")}</td>'
        f'<td>{_cell(snapshot["by_zone"][key], "vessels")}</td></tr>'
        for key, label in ZONES
    )
    rows += (
        f'<tr class="dbm-total"><td>Total</td><td>{_cell(totals, "bulk_carriers_estimated")}</td>'
        f'<td>{_cell(totals, "unclassified")}</td><td>{_cell(totals, "vessels")}</td></tr>'
    )
    table = (
        '<div class="dbm-table-wrap"><table class="dbm-table">'
        "<caption>Waiting / all heard, by zone</caption>"
        "<thead><tr><th>Zone</th><th>Bulk carriers (est.)</th><th>Unclassified</th>"
        "<th>All vessels</th></tr></thead>"
        f"<tbody>{rows}</tbody></table></div>"
    )
    age_hours = (built_at - _when(snapshot["taken_at_utc"])).total_seconds() / 3600
    stale = ""
    if age_hours >= STALE_AFTER_HOURS:
        age = f"{age_hours / 24:.0f} days" if age_hours >= 48 else f"{age_hours:.0f} hours"
        stale = (
            f'<div class="dbm-cap">This was the latest snapshot when the page was built, '
            f"{age} old.</div>"
        )
    method = (
        '<div class="dbm-cap">Vessels heard on coastal AIS receivers during one listen '
        "over the Panama Canal approaches (8.4N to 9.7N, 80.2W to 79.3W). Pacific side is "
        "south of 9.0N, Atlantic side from 9.28N, the canal and Gatun Lake in between. "
        "Waiting means at anchor, or under 0.5 knots and not moored. Bulk carriers "
        "(estimated) are ships broadcasting an AIS cargo type, 180 to 240m long and up to "
        "33m wide, so some container and general cargo ships of that size are included. "
        "Unclassified ships have not yet broadcast the details needed to tell. Ships out of "
        "receiver range or not transmitting are missed. Counts only: no ship names, "
        "identities or positions are shown.</div>"
    )
    return cards + table + stale + method


def credit_html() -> str:
    return f'<div class="dbm-cap dbm-credit">{escape(CREDIT)}</div>'
