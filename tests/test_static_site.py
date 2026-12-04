"""Static HTML/JSON contract checks without network or a Streamlit server."""

from datetime import datetime, timezone
from html.parser import HTMLParser
import json
import unittest

import pandas as pd

from build_site import render_page, sections_metadata
from site_data import Measure, export_snapshot, weekly_totals


class Document(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class StaticSiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        index = pd.date_range("2025-01-05", "2026-11-29", freq="W-SUN")
        weekly = pd.Series(range(100, 100 + len(index)), index=index, dtype=float)
        average = (weekly / 1_000_000).rolling(4, min_periods=4).mean()
        labels = {
            "pilbara": "Pilbara", "brazil": "Brazil", "hay_point": "Hay Point",
            "china": "China imports", "cape": "Cape of Good Hope",
            "suez": "Suez", "panama": "Panama",
        }
        cls.measures = {
            key: Measure(key, label, average, weekly, index[-1])
            for key, label in labels.items()
        }
        cls.updated = datetime(2026, 12, 4, 12, 30, tzinfo=timezone.utc)
        cls.snapshot = export_snapshot(cls.measures, cls.updated)
        cls.snapshot["sections"] = sections_metadata(cls.measures)
        cls.html = render_page(
            cls.measures, cls.snapshot, cls.updated, "https://example.com/monitor/",
        )
        cls.document = Document()
        cls.document.feed(cls.html)

    def test_four_sections_seven_charts_and_four_summary_cards(self):
        anchors = {
            attrs["id"] for _, attrs in self.document.tags
            if attrs.get("class") == "dbm-sec"
        }
        self.assertEqual(anchors, {"iron-ore", "coal", "china", "routes"})
        self.assertEqual(self.html.count('class="plotly-graph-div"'), 7)
        summary = self.html.split('class="dbm-cards fit"', 1)[1].split('id="iron-ore"', 1)[0]
        self.assertEqual(summary.count('class="dbm-card"'), 4)

    def test_social_metadata_uses_absolute_image_url_when_provided(self):
        meta = {
            attrs.get("property", attrs.get("name")): attrs.get("content")
            for tag, attrs in self.document.tags if tag == "meta"
        }
        self.assertEqual(meta["og:title"], "Dry Bulk Monitor")
        self.assertEqual(meta["og:image"], "https://example.com/monitor/og.png")
        self.assertEqual(meta["twitter:image"], meta["og:image"])
        self.assertEqual(meta["og:image:width"], "1200")
        self.assertEqual(meta["og:image:height"], "630")
        self.assertEqual(meta["twitter:card"], "summary_large_image")

    def test_both_author_links_open_in_new_tabs_and_footer_is_utc(self):
        links = [
            attrs for tag, attrs in self.document.tags
            if tag == "a" and attrs.get("class") == "dbm-author-link"
        ]
        self.assertEqual(len(links), 2)
        for link in links:
            self.assertEqual(link["href"], "https://www.linkedin.com/in/adamgormley")
            self.assertEqual(link["target"], "_blank")
            self.assertIn("noopener", link["rel"])
        self.assertIn("Updated 04 Dec 2026 at 12:30:00 UTC", self.html)
        self.assertIn("<details", self.html)

    def test_export_is_strict_json_with_full_history_and_exact_baselines(self):
        exported = json.loads(json.dumps(self.snapshot, allow_nan=False))
        self.assertEqual(len(exported["series"]), 7)
        for series in exported["series"].values():
            rows = series["weekly_series"]
            self.assertGreater(len(rows), 52)
            self.assertEqual(len(series["displayed_weeks"]), 26)
            self.assertIsNone(rows[0]["four_week_average"])
            self.assertEqual(
                rows[-1]["year_earlier_four_week_average"],
                rows[-53]["four_week_average"],
            )
            latest = rows[-1]
            self.assertAlmostEqual(
                latest["year_on_year_pct"],
                (latest["four_week_average"] / latest["year_earlier_four_week_average"] - 1) * 100,
            )
            self.assertEqual(series["latest"]["week_ending"], rows[-1]["week_ending"])

    def test_weekly_export_excludes_incomplete_weeks_instead_of_zero_filling(self):
        dates = pd.date_range("2026-11-02", "2026-11-15", freq="D")
        frame = pd.DataFrame({"date": dates, "imports": 2.0})
        index = pd.date_range("2026-11-08", "2026-11-15", freq="W-SUN")
        average = pd.Series([1.0, 1.0], index=index)
        totals = weekly_totals(frame.drop(index=0), "imports", average, expected_count=7)
        self.assertTrue(pd.isna(totals.iloc[0]))
        self.assertEqual(totals.iloc[1], 14)


if __name__ == "__main__":
    unittest.main()
