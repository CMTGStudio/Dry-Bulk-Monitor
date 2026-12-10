"""
Dry Cargo Ledger - AIS coverage test.

Listens to the free Open Waters AIS feed (an aisstream.io-compatible stream) for a set number of minutes and records
every ship seen in two areas: the Guinea coast (Simandou/Morebaya and Kamsar)
and the Panama Canal approaches. At the end it prints and saves a summary so we
can judge whether free AIS coverage is good enough to build a live tracker on.

Run:  python coverage_test.py 60      (minutes; default 60)
Needs AIS_TOKEN (a free Open Waters personal token), read from the .env file
next to this script (gitignored) or from the environment.
"""

import asyncio
import csv
import json
import os
import ssl
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import certifi
import websockets
from dotenv import load_dotenv

# Variables already set in the environment win over .env.
load_dotenv(Path(__file__).with_name(".env"))

# Open Waters speaks the same format aisstream.io used, so only the address changes.
API_URL = os.environ.get("AIS_URL", "wss://ais.openwaters.io/v0/stream")

# Open Waters asks every client to name itself with an app, version and a URL or email.
# Update the URL with SITE_URL in build_site.py when the custom domain goes live.
USER_AGENT = "dry-cargo-ledger-coverage-test/1.0 (https://drycargoledger.vercel.app)"

# Verify TLS against certifi's CA bundle: python.org builds on macOS ship without
# system certificates, which otherwise fails with CERTIFICATE_VERIFY_FAILED.
SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())

# Areas to watch: name -> (south lat, west lon, north lat, east lon)
REGIONS = {
    "Guinea coast": (8.8, -15.8, 11.3, -13.0),     # Morebaya anchorage to Kamsar
    "Panama approaches": (8.4, -80.2, 9.7, -79.3),  # Balboa (Pacific) and Colon (Atlantic)
}

POSITIONS_FILE = "coverage_positions.csv"
SUMMARY_FILE = "coverage_summary.txt"


def region_for(lat, lon):
    for name, (s, w, n, e) in REGIONS.items():
        if s <= lat <= n and w <= lon <= e:
            return name
    return None


class Tally:
    """Keeps what we know about each ship, per region."""

    def __init__(self):
        self.messages = 0
        self.ships = {}  # mmsi -> dict

    def ship(self, mmsi):
        return self.ships.setdefault(mmsi, {
            "name": "", "region": None, "type": None, "length": None,
            "draught": None, "sog": None, "status": None, "positions": 0,
            "lat": None, "lon": None,
        })

    def handle(self, msg, writer):
        self.messages += 1
        kind = msg.get("MessageType")
        meta = msg.get("MetaData", {})
        mmsi = meta.get("MMSI")
        if mmsi is None:
            return
        s = self.ship(mmsi)
        if meta.get("ShipName"):
            s["name"] = meta["ShipName"].strip()
        lat, lon = meta.get("latitude"), meta.get("longitude")

        if kind == "PositionReport":
            body = msg.get("Message", {}).get("PositionReport", {})
            lat = body.get("Latitude", lat)
            lon = body.get("Longitude", lon)
            s["sog"] = body.get("Sog")
            s["status"] = body.get("NavigationalStatus")
            s["positions"] += 1
            if lat is not None and lon is not None:
                s["lat"], s["lon"] = lat, lon
                s["region"] = region_for(lat, lon) or s["region"]
                writer.writerow([meta.get("time_utc", ""), mmsi, s["name"], s["region"],
                                 lat, lon, s["sog"], s["status"]])
        elif kind == "ShipStaticData":
            body = msg.get("Message", {}).get("ShipStaticData", {})
            s["type"] = body.get("Type")
            dim = body.get("Dimension") or {}
            if dim.get("A") is not None and dim.get("B") is not None:
                s["length"] = dim["A"] + dim["B"]
            s["draught"] = body.get("MaximumStaticDraught")
            if s["region"] is None and lat is not None and lon is not None:
                s["region"] = region_for(lat, lon)

    def summary(self, minutes_run):
        lines = [f"AIS coverage test, {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC, "
                 f"{minutes_run:.0f} minutes, {self.messages:,} messages", ""]
        for name in REGIONS:
            ships = [s for s in self.ships.values() if s["region"] == name]
            cargo = [s for s in ships if s["type"] is not None and 70 <= s["type"] <= 79]
            big = [s for s in ships if (s["length"] or 0) >= 180]
            capes = [s for s in ships if (s["length"] or 0) >= 270]
            still = [s for s in ships if s["sog"] is not None and s["sog"] < 0.5]
            lines += [
                f"== {name} ==",
                f"  Ships seen:                     {len(ships)}",
                f"  Cargo ships (AIS type 70-79):   {len(cargo)}",
                f"  180m+ long (Supramax and up):   {len(big)}",
                f"  270m+ long (Capesize size):     {len(capes)}",
                f"  Stationary (anchored/waiting):  {len(still)}",
                f"  Position reports:               {sum(s['positions'] for s in ships)}",
            ]
            named = sorted(big, key=lambda s: -(s["length"] or 0))[:10]
            if named:
                lines.append("  Largest ships seen:")
                for s in named:
                    lines.append(f"    {s['name'] or '(no name)':<24} {s['length'] or '?':>4}m  "
                                 f"draught {s['draught'] or '?'}m  speed {s['sog'] if s['sog'] is not None else '?'}kn")
            lines.append("")
        return "\n".join(lines)


async def run(minutes, api_key):
    tally = Tally()
    end = time.time() + minutes * 60
    started = time.time()
    next_report = started + 60
    boxes = [[[s, w], [n, e]] for (s, w, n, e) in REGIONS.values()]
    subscription = {
        "APIKey": api_key,
        "BoundingBoxes": boxes,
        "FilterMessageTypes": ["PositionReport", "ShipStaticData"],
    }
    with open(POSITIONS_FILE, "a", newline="") as f:
        writer = csv.writer(f)
        if f.tell() == 0:
            writer.writerow(["time_utc", "mmsi", "name", "region", "lat", "lon", "sog", "nav_status"])
        while time.time() < end:
            try:
                async with websockets.connect(
                    API_URL, ping_interval=20, user_agent_header=USER_AGENT,
                    ssl=SSL_CONTEXT if API_URL.startswith("wss://") else None,
                ) as ws:
                    await ws.send(json.dumps(subscription))  # must be sent within 3 seconds
                    print("Connected. Listening...", flush=True)
                    while time.time() < end:
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=30)
                        except asyncio.TimeoutError:
                            raw = None
                        if raw:
                            msg = json.loads(raw)
                            if "error" in msg:
                                print("AIS feed error:", msg["error"], flush=True)
                                return tally, (time.time() - started) / 60
                            tally.handle(msg, writer)
                        if time.time() >= next_report:
                            f.flush()
                            counts = {n: sum(1 for s in tally.ships.values() if s["region"] == n)
                                      for n in REGIONS}
                            mins = (time.time() - started) / 60
                            print(f"[{mins:4.0f} min] messages {tally.messages:,} | "
                                  + " | ".join(f"{n}: {c} ships" for n, c in counts.items()), flush=True)
                            next_report += 60
            except (websockets.ConnectionClosed, OSError) as e:
                print(f"Connection dropped ({e}); reconnecting in 5s...", flush=True)
                await asyncio.sleep(5)
    return tally, (time.time() - started) / 60


def main():
    minutes = float(sys.argv[1]) if len(sys.argv) > 1 else 60
    api_key = os.environ.get("AIS_TOKEN")
    if not api_key:
        sys.exit("AIS_TOKEN is not set. Add AIS_TOKEN=<your Open Waters token> to .env.")
    print(f"Running coverage test for {minutes:.0f} minutes...", flush=True)
    tally, ran = asyncio.run(run(minutes, api_key))
    text = tally.summary(ran)
    with open(SUMMARY_FILE, "w") as f:
        f.write(text)
    print("\n" + text)
    print(f"Saved {SUMMARY_FILE} and {POSITIONS_FILE}")


if __name__ == "__main__":
    main()
