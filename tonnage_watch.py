"""
Dry Cargo Ledger - Panama tonnage watch.

Listens to the Open Waters AIS stream (aisstream.io-compatible /v0/stream) on the
Panama Canal approaches for a few minutes, then:

- updates a ships file of name, AIS type, length and beam by MMSI, which fills in
  over successive runs because ships send their static details only every few minutes;
- writes an aggregate snapshot: vessels seen and waiting on each side of the canal,
  "bulk carriers (estimated)" under bulker rule v1, and an unclassified count for
  ships whose details are not known yet.

Ships are classified against the ships file, not only against what arrived in this
run. Snapshots hold counts and timestamps only. The ships file holds ship-level data
(names, types, dimensions), so it is never published: in CI it lives in the GitHub
Actions cache, and locally in the gitignored tonnage_data folder.

Run:  python tonnage_watch.py                       (10 minutes, writes to tonnage_data/panama)
      python tonnage_watch.py --minutes 3 --data-dir data/panama --ships-file cache/ships.json
Needs AIS_TOKEN (an Open Waters personal token) in .env or the environment.
"""

import argparse
import asyncio
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import websockets

from ais_stream import connect, token, user_agent

USER_AGENT = user_agent("tonnage-watch")
ROOT = Path(__file__).resolve().parent
DEFAULT_DATA_DIR = ROOT / "tonnage_data" / "panama"
# Snapshots are only comparable at a fixed listen time. In the 60-minute coverage test,
# 10 minutes heard about 90% of the hour's vessels; a 3-minute run heard far fewer.
DEFAULT_MINUTES = 10.0

# Panama Canal approaches, Balboa (Pacific) to Colon (Atlantic): south, west, north, east.
BOX = (8.4, -80.2, 9.7, -79.3)

# Side of the canal by latitude. Miraflores Locks sit at about 9.02N and Gatun Locks at
# about 9.27N: south of 9.0N is the Pacific side, from 9.28N north the Atlantic side,
# and in between a ship is in the canal or Gatun Lake. Approximate, by design.
PACIFIC_BELOW_LAT = 9.0
ATLANTIC_FROM_LAT = 9.28
ZONES = ("pacific", "canal", "atlantic")

# Bulker rule v1, bounds inclusive. AIS has no bulk carrier type, so this is an estimate:
# cargo ships (AIS type 70-79) of roughly Handymax to Panamax size.
BULKER_RULE = {
    "version": 1,
    "ais_type": [70, 79],
    "length_m": [180, 240],
    "beam_max_m": 33,
}
LABELS = {
    "bulk_carriers_estimated": "bulk carriers (estimated)",
    "unclassified": "unclassified",
}

# A ship is waiting if it reports "at anchor", or is stopped (under 0.5 kn) and not
# "moored" (alongside a berth, so working cargo rather than queueing).
STATIONARY_KNOTS = 0.5
AT_ANCHOR, MOORED = 1, 5            # AIS navigational status codes
SOG_NOT_AVAILABLE = 102.3           # AIS sentinel for speed over ground

COUNT_KEYS = (
    "vessels", "vessels_waiting",
    "bulk_carriers_estimated", "bulk_carriers_estimated_waiting",
    "unclassified", "unclassified_waiting",
)


# ---------------------------------------------------------------------------
# Pure helpers (tested without a network)
# ---------------------------------------------------------------------------
def zone_for(lat, lon):
    """'pacific', 'canal' or 'atlantic' for a position inside BOX, else None."""
    south, west, north, east = BOX
    if not all(isinstance(v, (int, float)) for v in (lat, lon)):
        return None
    if not (south <= lat <= north and west <= lon <= east):
        return None
    if lat < PACIFIC_BELOW_LAT:
        return "pacific"
    if lat >= ATLANTIC_FROM_LAT:
        return "atlantic"
    return "canal"


def clean_name(name):
    """AIS pads names with '@' and spaces; return None when nothing is left."""
    if not isinstance(name, str):
        return None
    name = " ".join(name.replace("@", " ").split())
    return name or None


def static_details(body):
    """Name, AIS type, length and beam from a ShipStaticData message.

    AIS 'not available' values (type 0, dimensions summing to 0) are left out, so an
    unknown detail never overwrites a known one.
    """
    details = {}
    name = clean_name(body.get("Name"))
    if name:
        details["name"] = name
    ship_type = body.get("Type")
    if isinstance(ship_type, int) and 1 <= ship_type <= 99:
        details["type"] = ship_type
    dim = body.get("Dimension") or {}
    a, b, c, d = (dim.get(key) for key in "ABCD")
    if isinstance(a, int) and isinstance(b, int) and 0 < a + b < 500:
        details["length"] = a + b
    if isinstance(c, int) and isinstance(d, int) and 0 < c + d < 80:
        details["beam"] = c + d
    return details


def update_ship(ships, mmsi, day, details=None, static=False):
    """Record that a ship was seen on `day` and merge any known details into its entry."""
    entry = ships.setdefault(str(mmsi), {})
    entry.update(details or {})
    entry["last_seen"] = day
    if static:
        entry["static_seen"] = day
    return entry


def _within(value, low, high):
    return None if value is None else low <= value <= high


def classify(entry, rule=BULKER_RULE):
    """'bulk_carrier', 'other' or 'unclassified' for a ships-file entry.

    A ship is 'other' as soon as one known detail falls outside the rule (a tanker type,
    or a 300m length, is enough). It is 'unclassified' when every known detail fits but
    one the rule needs is missing, so nothing is guessed.
    """
    checks = [
        _within(entry.get("type"), *rule["ais_type"]),
        _within(entry.get("length"), *rule["length_m"]),
        _within(entry.get("beam"), 1, rule["beam_max_m"]),
    ]
    if any(check is False for check in checks):
        return "other"
    if any(check is None for check in checks):
        return "unclassified"
    return "bulk_carrier"


def is_waiting(sog, nav_status):
    if nav_status == AT_ANCHOR:
        return True
    if nav_status == MOORED or sog is None:
        return False
    return sog < STATIONARY_KNOTS


def summarise(latest, ships):
    """Counts by zone from each ship's latest position, classified against the ships file."""
    by_zone = {zone: dict.fromkeys(COUNT_KEYS, 0) for zone in ZONES}
    for mmsi, position in latest.items():
        zone = zone_for(position["lat"], position["lon"])
        if zone is None:
            continue
        counts = by_zone[zone]
        waiting = is_waiting(position["sog"], position["status"])
        counts["vessels"] += 1
        counts["vessels_waiting"] += waiting
        kind = classify(ships.get(str(mmsi), {}))
        if kind == "bulk_carrier":
            counts["bulk_carriers_estimated"] += 1
            counts["bulk_carriers_estimated_waiting"] += waiting
        elif kind == "unclassified":
            counts["unclassified"] += 1
            counts["unclassified_waiting"] += waiting
    totals = {key: sum(counts[key] for counts in by_zone.values()) for key in COUNT_KEYS}
    return {"totals": totals, "by_zone": by_zone}


class Watch:
    """Keeps each ship's latest position in this run and feeds the ships file."""

    def __init__(self, ships, day):
        self.ships = ships
        self.day = day
        self.messages = 0
        self.latest = {}  # mmsi -> {"lat", "lon", "sog", "status"}

    def handle(self, msg):
        kind = msg.get("MessageType")
        if kind not in ("PositionReport", "ShipStaticData"):
            return
        meta = msg.get("MetaData") or {}
        mmsi = meta.get("MMSI")
        if not isinstance(mmsi, int):
            return
        self.messages += 1
        body = (msg.get("Message") or {}).get(kind) or {}
        if body.get("Valid") is False:
            return
        if kind == "ShipStaticData":
            update_ship(self.ships, mmsi, self.day, static_details(body), static=True)
            return
        lat, lon = body.get("Latitude"), body.get("Longitude")
        if zone_for(lat, lon) is None:
            return
        sog = body.get("Sog")
        if not isinstance(sog, (int, float)) or sog >= SOG_NOT_AVAILABLE:
            sog = None
        self.latest[mmsi] = {
            "lat": lat, "lon": lon, "sog": sog, "status": body.get("NavigationalStatus"),
        }
        entry = update_ship(self.ships, mmsi, self.day)
        name = clean_name(meta.get("ShipName"))
        if name and "name" not in entry:
            entry["name"] = name


def ships_file_stats(ships):
    complete = sum(all(key in entry for key in ("type", "length", "beam")) for entry in ships.values())
    return {"ships": len(ships), "with_type_length_and_beam": complete}


def build_snapshot(watch, taken_at, minutes):
    south, west, north, east = BOX
    return {
        "schema_version": 1,
        "taken_at_utc": taken_at.isoformat().replace("+00:00", "Z"),
        "listened_minutes": round(minutes, 1),
        "messages": watch.messages,
        "area": {
            "name": "Panama Canal approaches",
            "box": {"south": south, "west": west, "north": north, "east": east},
            "zones": {
                "pacific": f"south of {PACIFIC_BELOW_LAT}N",
                "canal": f"{PACIFIC_BELOW_LAT}N to {ATLANTIC_FROM_LAT}N",
                "atlantic": f"from {ATLANTIC_FROM_LAT}N",
            },
        },
        "source": (
            "Open Waters AIS, aisstream-compatible stream (wss://ais.openwaters.io/v0/stream). "
            "Class A position and static reports only."
        ),
        "bulker_rule": BULKER_RULE,
        "labels": LABELS,
        "ships_file": ships_file_stats(watch.ships),
        **summarise(watch.latest, watch.ships),
    }


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------
def load_ships(path):
    path = Path(path)
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))["ships"]


def save_ships(path, ships):
    """One ship per line, sorted by MMSI, so each run's git diff shows only what changed."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f"{json.dumps(mmsi)}: {json.dumps(ships[mmsi], sort_keys=True, ensure_ascii=False)}"
        for mmsi in sorted(ships, key=int)
    ]
    path.write_text(
        '{\n"schema_version": 1,\n"ships": {\n' + ",\n".join(lines) + "\n}\n}\n",
        encoding="utf-8",
    )


def save_snapshot(data_dir, snapshot):
    """Write latest.json and append one line to snapshots/YYYY-MM.jsonl."""
    data_dir = Path(data_dir)
    (data_dir / "snapshots").mkdir(parents=True, exist_ok=True)
    (data_dir / "latest.json").write_text(json.dumps(snapshot, indent=2) + "\n", encoding="utf-8")
    month = snapshot["taken_at_utc"][:7]
    with (data_dir / "snapshots" / f"{month}.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(snapshot, separators=(",", ":")) + "\n")


# ---------------------------------------------------------------------------
# Listening
# ---------------------------------------------------------------------------
async def listen(watch, minutes, api_key):
    """Fill `watch` for `minutes`, reconnecting on drops. Returns minutes listened."""
    started = time.time()
    end = started + minutes * 60
    south, west, north, east = BOX
    subscription = {
        "APIKey": api_key,
        "BoundingBoxes": [[[south, west], [north, east]]],
        "FilterMessageTypes": ["PositionReport", "ShipStaticData"],
    }
    while time.time() < end:
        try:
            async with connect(USER_AGENT) as ws:
                await ws.send(json.dumps(subscription))
                print("Connected. Listening...", flush=True)
                while time.time() < end:
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=30)
                    except asyncio.TimeoutError:
                        continue
                    msg = json.loads(raw)
                    if "error" in msg:
                        raise RuntimeError(f"AIS feed error: {msg['error']}")
                    watch.handle(msg)
        except (websockets.ConnectionClosed, OSError) as e:
            print(f"Connection dropped ({e}); reconnecting in 5s...", flush=True)
            await asyncio.sleep(5)
    return (time.time() - started) / 60


def describe(snapshot):
    lines = []
    for zone in (*ZONES, "totals"):
        c = snapshot["totals"] if zone == "totals" else snapshot["by_zone"][zone]
        lines.append(
            f"{zone.capitalize():<9} {c['vessels']:>4} vessels ({c['vessels_waiting']} waiting) | "
            f"{LABELS['bulk_carriers_estimated']}: {c['bulk_carriers_estimated']} "
            f"({c['bulk_carriers_estimated_waiting']} waiting) | "
            f"{LABELS['unclassified']}: {c['unclassified']} ({c['unclassified_waiting']} waiting)"
        )
    stats = snapshot["ships_file"]
    lines.append(
        f"Ships file: {stats['ships']} ships, {stats['with_type_length_and_beam']} with type, length and beam"
    )
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Panama tonnage watch snapshot.")
    parser.add_argument("--minutes", type=float, default=DEFAULT_MINUTES)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR,
                        help="Where snapshots go (published in CI: counts only).")
    parser.add_argument("--ships-file", type=Path, default=None,
                        help="Private ships file (default: DATA_DIR/ships.json; CI keeps it in the Actions cache).")
    args = parser.parse_args(argv)

    api_key = token()
    if not api_key:
        sys.exit("AIS_TOKEN is not set. Add AIS_TOKEN=<your Open Waters token> to .env.")
    ships_path = args.ships_file or args.data_dir / "ships.json"
    started_at = datetime.now(timezone.utc).replace(microsecond=0)
    watch = Watch(load_ships(ships_path), started_at.date().isoformat())
    print(f"Listening on the Panama approaches for {args.minutes:g} minutes...", flush=True)
    try:
        ran = asyncio.run(listen(watch, args.minutes, api_key))
    except RuntimeError as e:
        sys.exit(str(e))
    if watch.messages == 0:
        sys.exit("No vessel messages received; not writing a snapshot.")
    snapshot = build_snapshot(watch, started_at, ran)
    save_ships(ships_path, watch.ships)
    save_snapshot(args.data_dir, snapshot)
    print(describe(snapshot))
    print(f"Saved {args.data_dir / 'latest.json'} (counts) and {ships_path} (ships file, private)")


if __name__ == "__main__":
    main()
