"""Tonnage Watch on the site: counts and timestamps only, credit under the section."""

import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd

import tonnage_site as ts
import tonnage_watch
from build_site import build, render_page, sections_metadata
from site_data import Measure, export_measure, export_snapshot, measures_from_export

BUILT = datetime(2026, 12, 14, 21, 0, tzinfo=timezone.utc)


def zone(vessels, waiting, bulk, bulk_waiting, unclassified, unclassified_waiting):
    return {
        "vessels": vessels, "vessels_waiting": waiting,
        "bulk_carriers_estimated": bulk, "bulk_carriers_estimated_waiting": bulk_waiting,
        "unclassified": unclassified, "unclassified_waiting": unclassified_waiting,
    }


# Shaped like the real 14 Dec 17:44 snapshot, plus fields that must never be shown.
SNAPSHOT = {
    "schema_version": 1,
    "taken_at_utc": "2026-12-14T17:44:31Z",
    "listened_minutes": 10.1,
    "messages": 1259,
    "bulker_rule": {"version": 1, "ais_type": [70, 79], "length_m": [180, 240], "beam_max_m": 33},
    "ships_file": {"ships": 348, "with_type_length_and_beam": 189},
    "totals": zone(345, 231, 27, 16, 153, 112),
    "by_zone": {
        "pacific": zone(100, 77, 5, 5, 59, 45),
        "canal": zone(94, 51, 6, 1, 30, 18),
        "atlantic": zone(151, 103, 16, 10, 64, 49),
    },
    # Planted: a future file format must not be able to leak these.
    "ships": {"352001234": {"name": "PLANTED NAME", "lat": 8.9, "lon": -79.5}},
}


class SnapshotTests(unittest.TestCase):
    def test_count_keys_match_the_watcher(self):
        self.assertEqual(ts.COUNT_KEYS, tonnage_watch.COUNT_KEYS)

    def test_only_counts_and_timestamps_survive(self):
        clean = ts.sanitise(SNAPSHOT)
        self.assertEqual(clean["totals"]["bulk_carriers_estimated_waiting"], 16)
        self.assertEqual(clean["taken_at_utc"], "2026-12-14T17:44:31Z")
        text = json.dumps(clean)
        for leak in ("PLANTED NAME", "352001234", "lat", "lon", "ships_file", "messages"):
            self.assertNotIn(leak, text)

    def test_malformed_snapshots_are_rejected(self):
        broken = []
        for change in (
            lambda s: s.update(schema_version=2),
            lambda s: s.pop("taken_at_utc"),
            lambda s: s.update(taken_at_utc="not a date"),
            lambda s: s["totals"].update(vessels=-1),
            lambda s: s["by_zone"]["canal"].update(vessels="94"),
            lambda s: s["by_zone"].pop("atlantic"),
        ):
            snapshot = copy.deepcopy(SNAPSHOT)
            change(snapshot)
            broken.append(ts.sanitise(snapshot))
        self.assertEqual(broken, [None] * 6)

    def test_snapshot_file_override_is_read_and_sanitised(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "latest.json"
            path.write_text(json.dumps(SNAPSHOT))
            with patch.dict("os.environ", {"TONNAGE_SNAPSHOT_FILE": str(path)}):
                self.assertEqual(ts.load_snapshot(), ts.sanitise(SNAPSHOT))


class SectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        index = pd.date_range("2025-01-01", "2026-12-04", freq="D")
        daily = pd.Series(range(100, 100 + len(index)), index=index, dtype=float)
        weekly = daily.rolling(7, min_periods=7).sum()
        average = (daily.rolling(28, min_periods=28).sum() / 1_000_000) / 4.0
        labels = {
            "pilbara": "Pilbara", "brazil": "Brazil", "hay_point": "Hay Point",
            "china": "China imports", "cape": "Cape of Good Hope", "suez": "Suez", "panama": "Panama",
        }
        cls.measures = {key: Measure(key, label, average, weekly, index[-1]) for key, label in labels.items()}
        cls.snapshot = export_snapshot(cls.measures, BUILT)
        cls.snapshot["sections"] = sections_metadata(cls.measures)

    def page(self, tonnage):
        snapshot = dict(self.snapshot, tonnage_watch=tonnage)
        return render_page(self.measures, snapshot, BUILT)

    def test_section_shows_counts_timestamp_and_credit_directly_under_it(self):
        html = self.page(ts.sanitise(SNAPSHOT))
        section = html[html.index('id="tonnage-watch"'):html.index('<details class="dbm-sources"')]
        self.assertIn("16 bulk carriers (estimated) waiting at the Panama Canal", section)
        self.assertIn("14 Dec 2026 at 17:44 UTC", section)
        self.assertIn("receivers over 10 minutes", section)
        self.assertNotIn("Live AIS", section)
        self.assertIn("5 <span>/ 5</span>", section)        # Pacific bulk carriers
        self.assertIn("112 <span>/ 153</span>", section)    # total unclassified
        # The credit line is the last thing in the section, right before Sources and method.
        self.assertTrue(section.rstrip().endswith(
            f'<div class="dbm-cap dbm-credit">{ts.CREDIT}</div>'
        ))
        self.assertNotIn("PLANTED NAME", html)
        self.assertNotIn("352001234", html)

    def test_section_is_in_the_nav_and_footer_names_open_waters(self):
        html = self.page(ts.sanitise(SNAPSHOT))
        self.assertIn('href="#tonnage-watch"', html)
        self.assertIn(
            "Data: IMF PortWatch, UN Global Platform; Panama vessel counts from Open Waters AIS", html,
        )

    def test_missing_snapshot_still_shows_section_and_credit(self):
        html = self.page(None)
        self.assertIn('id="tonnage-watch"', html)
        self.assertIn("No Tonnage Watch snapshot was available", html)
        self.assertIn(ts.CREDIT, html)

    def test_old_snapshot_says_how_old_it_is(self):
        clean = ts.sanitise(SNAPSHOT)
        self.assertNotIn("old.", ts.body_html(clean, BUILT))
        later = datetime(2026, 12, 17, 18, 0, tzinfo=timezone.utc)
        self.assertIn("3 days old.", ts.body_html(clean, later))


class ReuseDataTests(unittest.TestCase):
    def test_measures_round_trip_through_data_json_exactly(self):
        index = pd.date_range("2025-01-01", "2026-12-04", freq="D")
        daily = pd.Series([float(100 + (i % 9)) for i in range(len(index))], index=index)
        daily.iloc[40] = float("nan")   # a gap must stay a gap
        weekly = daily.rolling(7, min_periods=7).sum()
        average = (daily.rolling(28, min_periods=28).sum() / 1_000_000) / 4.0
        measures = {
            "pilbara": Measure("pilbara", "Pilbara", average, weekly, index[-1]),
            "panama": Measure("panama", "Panama", average * 1e6, weekly, index[-2], unit="bulkers", decimals=0),
        }
        # Through strict JSON, as data.json is written and read.
        exported = json.loads(json.dumps(
            {"series": {key: export_measure(item) for key, item in measures.items()}}, allow_nan=False,
        ))
        rebuilt = measures_from_export(exported)
        for key in measures:
            self.assertEqual(export_measure(rebuilt[key]), exported["series"][key])
            self.assertEqual(rebuilt[key].daily_data_to, measures[key].daily_data_to)

    def test_build_with_reuse_data_makes_no_portwatch_calls(self):
        index = pd.date_range("2025-01-01", "2026-12-04", freq="D")
        daily = pd.Series(range(100, 100 + len(index)), index=index, dtype=float)
        weekly = daily.rolling(7, min_periods=7).sum()
        average = (daily.rolling(28, min_periods=28).sum() / 1_000_000) / 4.0
        keys = ["pilbara", "brazil", "hay_point", "china", "cape", "suez", "panama"]
        measures = {k: Measure(k, k.title(), average, weekly, index[-1]) for k in keys}
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            (output / "data.json").write_text(json.dumps(export_snapshot(measures, BUILT)))
            with patch("build_site.load_measures", side_effect=AssertionError("PortWatch called")), \
                    patch("tonnage_site.load_snapshot", return_value=ts.sanitise(SNAPSHOT)), \
                    patch("build_site.render_og", side_effect=lambda a, d: d.write_bytes(b"png")):
                result = build(output, reuse_data=True)
            self.assertEqual(result["tonnage_watch"]["totals"]["vessels"], 345)
            self.assertIn("16 bulk carriers (estimated)", (output / "index.html").read_text())


class PortWatchFallbackTests(unittest.TestCase):
    """When PortWatch stays unavailable, the build reuses the last PortWatch data and
    still refreshes the Tonnage watch snapshot (21 Dec 2026: a 429 failure left it stale)."""

    def setUp(self):
        index = pd.date_range("2025-01-01", "2026-12-04", freq="D")
        daily = pd.Series(range(100, 100 + len(index)), index=index, dtype=float)
        weekly = daily.rolling(7, min_periods=7).sum()
        average = (daily.rolling(28, min_periods=28).sum() / 1_000_000) / 4.0
        keys = ["pilbara", "brazil", "hay_point", "china", "cape", "suez", "panama"]
        self.measures = {k: Measure(k, k.title(), average, weekly, index[-1]) for k in keys}
        self.temporary = tempfile.TemporaryDirectory()
        self.output = Path(self.temporary.name)
        self.github_output = self.output.parent / f"{self.output.name}-github-output"
        self.addCleanup(self.temporary.cleanup)
        self.addCleanup(lambda: self.github_output.unlink(missing_ok=True))

    def build_with(self, error, write_previous=True, github=True):
        if write_previous:
            (self.output / "data.json").write_text(json.dumps(export_snapshot(self.measures, BUILT)))
        env = ({"GITHUB_ACTIONS": "true", "GITHUB_OUTPUT": str(self.github_output)}
               if github else {"GITHUB_ACTIONS": "false"})
        with patch("build_site.load_measures", side_effect=error), \
                patch("tonnage_site.load_snapshot", return_value=ts.sanitise(SNAPSHOT)), \
                patch("build_site.render_og", side_effect=lambda a, d: d.write_bytes(b"png")), \
                patch.dict("os.environ", env, clear=False), \
                patch("builtins.print") as printed:
            result = build(self.output)
        return result, "\n".join(" ".join(map(str, c.args)) for c in printed.call_args_list)

    def test_rate_limit_falls_back_to_the_last_data_and_refreshes_tonnage(self):
        import data
        result, log = self.build_with(data.PortWatchRateLimited("PortWatch is rate-limiting requests."))
        self.assertEqual(result["series"]["pilbara"],
                         export_snapshot(self.measures, BUILT)["series"]["pilbara"])
        self.assertEqual(result["tonnage_watch"]["totals"]["vessels"], 345)
        self.assertIn("16 bulk carriers (estimated)", (self.output / "index.html").read_text())
        self.assertIn("::warning title=PortWatch unavailable::PortWatch is rate-limiting", log)
        self.assertEqual(self.github_output.read_text(), "portwatch=reused\n")

    def test_token_required_and_connection_errors_fall_back_too(self):
        import data
        import requests
        for error in (data.PortWatchTokenRequired("499"), requests.ConnectionError("down")):
            with self.subTest(error=type(error).__name__):
                result, log = self.build_with(error, github=False)
                self.assertIn("Warning: PortWatch unavailable.", log)
                self.assertNotIn("::warning", log)
                self.assertEqual(result["tonnage_watch"]["totals"]["vessels"], 345)

    def test_bad_data_still_fails_the_build(self):
        with self.assertRaises(ValueError):
            self.build_with(ValueError("PortWatch returned duplicate daily observations."))

    def test_no_earlier_build_means_the_error_is_raised(self):
        import data
        with self.assertRaises(data.PortWatchRateLimited):
            self.build_with(data.PortWatchRateLimited("limited"), write_previous=False)


if __name__ == "__main__":
    unittest.main()
