"""Tonnage watch logic, with no network."""

from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import tonnage_watch as tw

DAY = "2026-12-14"
PACIFIC = (8.85, -79.5)     # Balboa anchorage
CANAL = (9.15, -79.8)       # Gatun Lake
ATLANTIC = (9.38, -79.92)   # Cristobal anchorage


def static(mmsi, name="BULK ONE", ship_type=70, dims=(150, 50, 16, 16), valid=True):
    a, b, c, d = dims
    return {
        "MessageType": "ShipStaticData",
        "MetaData": {"MMSI": mmsi, "ShipName": name},
        "Message": {"ShipStaticData": {
            "Name": f"{name}@@@@", "Type": ship_type, "Valid": valid,
            "Dimension": {"A": a, "B": b, "C": c, "D": d},
        }},
    }


def position(mmsi, where, sog=0.0, status=1, name="BULK ONE"):
    lat, lon = where
    return {
        "MessageType": "PositionReport",
        "MetaData": {"MMSI": mmsi, "ShipName": name},
        "Message": {"PositionReport": {
            "Latitude": lat, "Longitude": lon, "Sog": sog,
            "NavigationalStatus": status, "Valid": True,
        }},
    }


class ZoneAndStaticTests(unittest.TestCase):
    def test_zones_split_by_latitude_and_outside_box_is_none(self):
        self.assertEqual(tw.zone_for(*PACIFIC), "pacific")
        self.assertEqual(tw.zone_for(*CANAL), "canal")
        self.assertEqual(tw.zone_for(*ATLANTIC), "atlantic")
        self.assertEqual(tw.zone_for(9.28, -79.9), "atlantic")
        self.assertEqual(tw.zone_for(8.999, -79.5), "pacific")
        self.assertIsNone(tw.zone_for(10.5, -79.5))
        self.assertIsNone(tw.zone_for(91, 181))
        self.assertIsNone(tw.zone_for(None, -79.5))

    def test_static_details_drop_ais_not_available_values(self):
        body = {"Name": "  OCEAN@@ STAR@@ ", "Type": 0, "Dimension": {"A": 0, "B": 0, "C": 0, "D": 0}}
        self.assertEqual(tw.static_details(body), {"name": "OCEAN STAR"})
        body = {"Name": "@@@@", "Type": 71, "Dimension": {"A": 170, "B": 30, "C": 16, "D": 16}}
        self.assertEqual(tw.static_details(body), {"type": 71, "length": 200, "beam": 32})

    def test_unknown_details_never_overwrite_known_ones(self):
        ships = {}
        tw.update_ship(ships, 1, "2026-12-13", {"name": "A", "type": 70, "length": 200, "beam": 32}, static=True)
        tw.update_ship(ships, 1, DAY, tw.static_details({"Type": 0, "Dimension": {}}), static=True)
        self.assertEqual(ships["1"], {
            "name": "A", "type": 70, "length": 200, "beam": 32,
            "last_seen": DAY, "static_seen": DAY,
        })


class ClassifyTests(unittest.TestCase):
    def test_rule_v1_bounds_are_inclusive(self):
        for ship in [
            {"type": 70, "length": 180, "beam": 33},
            {"type": 79, "length": 240, "beam": 25},
        ]:
            self.assertEqual(tw.classify(ship), "bulk_carrier", ship)

    def test_one_known_detail_outside_the_rule_is_enough_for_other(self):
        for ship in [
            {"type": 80, "length": 200, "beam": 32},   # tanker
            {"type": 70, "length": 250, "beam": 32},   # too long
            {"type": 70, "length": 179, "beam": 32},   # too short
            {"type": 70, "length": 200, "beam": 34},   # too wide
            {"type": 60},                               # passenger, dimensions unknown
            {"length": 334},                            # type unknown, far too long
        ]:
            self.assertEqual(tw.classify(ship), "other", ship)

    def test_missing_detail_is_unclassified_not_guessed(self):
        for ship in [
            {},
            {"name": "NO DETAILS YET"},
            {"type": 70},
            {"type": 70, "length": 200},
            {"length": 200, "beam": 32},
        ]:
            self.assertEqual(tw.classify(ship), "unclassified", ship)

    def test_waiting(self):
        self.assertTrue(tw.is_waiting(3.0, tw.AT_ANCHOR))
        self.assertTrue(tw.is_waiting(0.2, 0))
        self.assertFalse(tw.is_waiting(0.0, tw.MOORED))
        self.assertFalse(tw.is_waiting(8.0, 0))
        self.assertFalse(tw.is_waiting(None, 0))


class RuleExampleTests(unittest.TestCase):
    """Real-world examples, run the way a live run sees them: AIS message -> ships file
    -> classification."""

    def classify_from_messages(self, *messages):
        watch = tw.Watch({}, DAY)
        for msg in messages:
            watch.handle(msg)
        return tw.classify(watch.ships["100"])

    def test_366m_container_ship_like_ym_worth_is_not_a_bulker(self):
        # 366m x 51m. Container ships often broadcast a cargo type (70 to 79), so the
        # size has to rule it out, and it does: too long and too wide.
        for ship_type in (70, 71, 79):
            with self.subTest(ship_type=ship_type):
                kind = self.classify_from_messages(static(100, "YM WORTH", ship_type, (300, 66, 25, 26)))
                self.assertEqual(kind, "other")

    def test_229m_by_32m_cargo_ship_is_a_bulker(self):
        kind = self.classify_from_messages(static(100, "SUPRAMAX", 70, (190, 39, 16, 16)))
        self.assertEqual(kind, "bulk_carrier")

    def test_ship_with_no_size_data_yet_is_unclassified(self):
        # Heard only by position so far: no static message yet.
        self.assertEqual(self.classify_from_messages(position(100, ATLANTIC)), "unclassified")
        # Static message with a cargo type but dimensions sent as 0 (AIS "not available").
        self.assertEqual(
            self.classify_from_messages(static(100, "NO SIZE", 70, (0, 0, 0, 0))), "unclassified",
        )

    def test_tankers_ais_type_80_to_89_are_not_bulkers(self):
        # Type alone rules a tanker out, even at bulker size or with no size data yet.
        for ship_type in (80, 84, 89):
            with self.subTest(ship_type=ship_type):
                self.assertEqual(
                    self.classify_from_messages(static(100, "TANKER", ship_type, (190, 39, 16, 16))),
                    "other",
                )
                self.assertEqual(
                    self.classify_from_messages(static(100, "TANKER", ship_type, (0, 0, 0, 0))),
                    "other",
                )


class PrivacyTests(unittest.TestCase):
    def test_a_run_keeps_the_ships_file_out_of_the_published_folder(self):
        async def fake_listen(watch, minutes, api_key):
            watch.handle(static(123456789, "PRIVATE NAME", 70, (190, 39, 16, 16)))
            watch.handle(position(123456789, PACIFIC, sog=0.0, status=1, name="PRIVATE NAME"))
            return minutes

        with tempfile.TemporaryDirectory() as temporary:
            published = Path(temporary) / "data" / "panama"
            private = Path(temporary) / "ships-cache" / "ships.json"
            with patch.object(tw, "listen", fake_listen), patch.object(tw, "token", return_value="t"):
                tw.main(["--data-dir", str(published), "--ships-file", str(private)])

            self.assertEqual(tw.load_ships(private)["123456789"]["name"], "PRIVATE NAME")
            month = datetime.now(timezone.utc).strftime("%Y-%m")
            published_files = sorted(p.relative_to(published).as_posix() for p in published.rglob("*") if p.is_file())
            self.assertEqual(published_files, ["latest.json", f"snapshots/{month}.jsonl"])
            for path in published.rglob("*"):
                if path.is_file():
                    text = path.read_text()
                    self.assertNotIn("PRIVATE NAME", text)
                    self.assertNotIn("123456789", text)
            latest = json.loads((published / "latest.json").read_text())
            self.assertEqual(latest["totals"]["bulk_carriers_estimated"], 1)
            self.assertEqual(latest["listened_minutes"], 10)

    def test_default_listen_time_is_10_minutes(self):
        self.assertEqual(tw.DEFAULT_MINUTES, 10)


class WatchTests(unittest.TestCase):
    def test_counts_use_the_ships_file_from_earlier_runs(self):
        # Ship 1's details came from an earlier run; this run only hears its position.
        ships = {"1": {"name": "OLD BULKER", "type": 70, "length": 225, "beam": 32, "last_seen": "2026-12-12"}}
        watch = tw.Watch(ships, DAY)
        for msg in [
            {"MessageType": "SubscriptionConfirmation", "Message": {}},
            position(1, PACIFIC, sog=0.1, status=1),
            static(2, "NEW BULKER", 70, (190, 39, 16, 16)),           # 229m x 32m
            position(2, ATLANTIC, sog=11.0, status=0),
            position(3, ATLANTIC, sog=0.0, status=1, name="MYSTERY"),  # no static yet
            static(4, "BOX SHIP", 71, (300, 66, 25, 26)),             # 366m: other
            position(4, CANAL, sog=0.0, status=0),
            static(5, "BAD", 70, valid=False),
            position(6, (10.5, -79.5)),                                # outside the box
        ]:
            watch.handle(msg)
        snapshot = tw.build_snapshot(watch, datetime(2026, 12, 14, 9, 11, tzinfo=timezone.utc), 6)
        totals = snapshot["totals"]
        self.assertEqual(totals, {
            "vessels": 4, "vessels_waiting": 3,
            "bulk_carriers_estimated": 2, "bulk_carriers_estimated_waiting": 1,
            "unclassified": 1, "unclassified_waiting": 1,
        })
        self.assertEqual(snapshot["by_zone"]["pacific"]["bulk_carriers_estimated_waiting"], 1)
        self.assertEqual(snapshot["by_zone"]["atlantic"]["unclassified"], 1)
        self.assertEqual(snapshot["by_zone"]["canal"]["vessels_waiting"], 1)
        self.assertEqual(snapshot["labels"]["bulk_carriers_estimated"], "bulk carriers (estimated)")
        self.assertEqual(snapshot["bulker_rule"]["version"], 1)
        self.assertEqual(snapshot["taken_at_utc"], "2026-12-14T09:11:00Z")
        # Ships file: names from static data or metadata, positions never stored.
        self.assertEqual(ships["2"]["name"], "NEW BULKER")
        self.assertEqual(ships["3"], {"name": "MYSTERY", "last_seen": DAY})
        self.assertNotIn("6", ships)   # outside the box
        self.assertNotIn("5", ships)   # invalid message
        for entry in ships.values():
            self.assertFalse({"lat", "lon", "sog"} & set(entry))
        self.assertEqual(snapshot["ships_file"], {"ships": 4, "with_type_length_and_beam": 3})
        self.assertNotIn('"lat"', json.dumps(snapshot))
        self.assertNotIn("MYSTERY", json.dumps(snapshot))

    def test_latest_position_wins_within_a_run(self):
        watch = tw.Watch({}, DAY)
        watch.handle(position(7, ATLANTIC, sog=0.0, status=1))
        watch.handle(position(7, CANAL, sog=6.0, status=0))
        counts = tw.summarise(watch.latest, watch.ships)
        self.assertEqual(counts["by_zone"]["canal"]["vessels"], 1)
        self.assertEqual(counts["by_zone"]["atlantic"]["vessels"], 0)
        self.assertEqual(counts["totals"]["vessels_waiting"], 0)


class FileTests(unittest.TestCase):
    def test_ships_file_round_trips_one_ship_per_line_sorted_by_mmsi(self):
        ships = {
            "636012345": {"name": "B", "type": 70, "length": 229, "beam": 32, "last_seen": DAY},
            "35000001": {"last_seen": DAY},
        }
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "panama" / "ships.json"
            tw.save_ships(path, ships)
            self.assertEqual(tw.load_ships(path), ships)
            lines = path.read_text().splitlines()
            self.assertTrue(lines[3].startswith('"35000001"'))
            self.assertTrue(lines[4].startswith('"636012345"'))
            tw.save_ships(path, {})
            self.assertEqual(tw.load_ships(path), {})
            self.assertEqual(tw.load_ships(Path(temporary) / "missing.json"), {})

    def test_snapshots_append_by_month_and_latest_is_replaced(self):
        with tempfile.TemporaryDirectory() as temporary:
            data = Path(temporary)
            for stamp in ["2026-12-14T09:11:00Z", "2026-12-14T09:41:00Z", "2027-01-01T00:11:00Z"]:
                tw.save_snapshot(data, {"taken_at_utc": stamp, "totals": {}})
            december = (data / "snapshots" / "2026-12.jsonl").read_text().splitlines()
            self.assertEqual([json.loads(line)["taken_at_utc"] for line in december],
                             ["2026-12-14T09:11:00Z", "2026-12-14T09:41:00Z"])
            self.assertTrue((data / "snapshots" / "2027-01.jsonl").exists())
            self.assertEqual(json.loads((data / "latest.json").read_text())["taken_at_utc"],
                             "2027-01-01T00:11:00Z")


if __name__ == "__main__":
    unittest.main()
