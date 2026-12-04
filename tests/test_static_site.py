"""Static HTML/JSON contract checks without network or a Streamlit server."""

from datetime import datetime, timezone
from dataclasses import replace
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

import pandas as pd

import dbm_style as ui
from build_site import FAVICONS, build, render_page, sections_metadata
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
        self.assertEqual(meta["og:title"], "Dry Cargo Ledger")
        self.assertEqual(meta["og:site_name"], "Dry Cargo Ledger")
        self.assertEqual(meta["twitter:title"], "Dry Cargo Ledger")
        self.assertEqual(meta["og:image"], "https://example.com/monitor/og.png")
        self.assertEqual(meta["twitter:image"], meta["og:image"])
        self.assertEqual(meta["og:image:width"], "1200")
        self.assertEqual(meta["og:image:height"], "630")
        self.assertEqual(meta["twitter:card"], "summary_large_image")
        self.assertEqual(
            meta["og:description"],
            "Dry bulk shipping, on the record. Weekly port and route data on the dry bulk market.",
        )
        self.assertEqual(meta["twitter:description"], meta["og:description"])

    def test_new_brand_and_all_four_favicon_sizes_are_in_the_page(self):
        self.assertIn("<title>Dry Cargo Ledger</title>", self.html)
        self.assertEqual(self.html.count('class="dbm-word">Dry Cargo Ledger</span>'), 2)
        self.assertNotIn("Dry Bulk Monitor", self.html)
        self.assertNotIn("dbm-favicon", self.html)
        icons = {
            attrs["sizes"]: attrs["href"]
            for tag, attrs in self.document.tags
            if tag == "link" and "icon" in attrs.get("rel", "")
        }
        self.assertEqual(icons, {
            f"{size}x{size}": f"dcl-favicon-{size}.png"
            for size in (16, 32, 180, 512)
        })

    def test_default_social_urls_use_the_public_site(self):
        html = render_page(self.measures, self.snapshot, self.updated)
        document = Document()
        document.feed(html)
        meta = {
            attrs.get("property", attrs.get("name")): attrs.get("content")
            for tag, attrs in document.tags if tag == "meta"
        }
        self.assertEqual(meta["og:url"], "https://drycargoledger.vercel.app/")
        self.assertEqual(meta["og:image"], "https://drycargoledger.vercel.app/og.png")
        self.assertEqual(meta["twitter:image"], meta["og:image"])

    def test_build_copies_new_icons_and_removes_only_obsolete_favicons(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary)
            (output / "dbm-favicon.png").write_bytes(b"old icon")
            (output / "dbm-favicon-dbm-32.png").write_bytes(b"old icon")
            (output / "dcl-favicon.png").write_bytes(b"unused icon")
            (output / "dcl-icon-old.svg").write_text("<svg/>")
            (output / "favicon.ico").write_bytes(b"unused icon")
            (output / "keep.txt").write_text("Keep unrelated files.")
            with patch("build_site.load_measures", return_value=self.measures), patch(
                "build_site.render_og",
                side_effect=lambda average, destination: destination.write_bytes(b"test image"),
            ):
                build(output)
            self.assertFalse(list(output.glob("dbm-favicon*")))
            for obsolete in ["dcl-favicon.png", "dcl-icon-old.svg", "favicon.ico"]:
                self.assertFalse((output / obsolete).exists())
            self.assertEqual((output / "keep.txt").read_text(), "Keep unrelated files.")
            for favicon in FAVICONS:
                self.assertEqual((output / favicon.name).read_bytes(), favicon.read_bytes())

    def test_final_brand_artwork_exists_and_tagline_comes_from_brand_settings(self):
        for asset in [ui.FAVICON, ui.ICON, ui.ICON_PNG, *FAVICONS]:
            self.assertTrue(asset.is_file(), str(asset))
        self.assertIn('class="dbm-tagline">' + ui.BRAND["tagline"], self.html)
        self.assertIn(ui.ICON.read_text().split('<g ', 1)[1], self.html)
        with patch.dict(ui.BRAND, {"tagline": "A replacement brand tagline."}):
            html = render_page(self.measures, self.snapshot, self.updated)
        self.assertIn('class="dbm-tagline">A replacement brand tagline.', html)
        self.assertIn(
            'content="A replacement brand tagline. Weekly port and route data on the dry bulk market."',
            html,
        )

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
        self.assertIn("Weekly market intel by ", self.html)
        self.assertNotIn("Analysis", self.html)

    def test_market_view_is_between_the_masthead_and_at_a_glance(self):
        snapshot = dict(self.snapshot, market_view={
            "week_of": "2026-12-07", "view": ["Weekly broker commentary."], "rates": [],
        })
        html = render_page(self.measures, snapshot, self.updated)
        self.assertLess(html.index('class="dbm-chain"'), html.index('<aside class="dbm-market-view"'))
        self.assertLess(
            html.index('<aside class="dbm-market-view"'),
            html.index('class="dbm-eyebrow"'),
        )
        snapshot["market_view"]["view"] = []
        hidden = render_page(self.measures, snapshot, self.updated)
        self.assertNotIn('<aside class="dbm-market-view"', hidden)
        self.assertNotIn('<aside class="dbm-market-view"', self.html)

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

    def test_routes_headline_uses_largest_absolute_year_on_year_change(self):
        for changes, expected in [
            ([-12, 25, -41], "Panama"),
            ([-50, 25, -10], "Cape of Good Hope"),
            ([-12, 55, -41], "Suez"),
        ]:
            with self.subTest(changes=changes):
                measures = self.measures.copy()
                for key, change in zip(["cape", "suez", "panama"], changes):
                    average = pd.Series(100.0, index=measures[key].average.index)
                    average.iloc[-2:] = 100 * (1 + change / 100)
                    measures[key] = replace(measures[key], average=average)
                self.assertTrue(
                    sections_metadata(measures)[-1]["headline"].startswith(expected + " transits"),
                )

    def test_phone_masthead_is_compact_and_desktop_keeps_both_years(self):
        html = ui.masthead_html(pd.Timestamp("2026-11-22"), routes_to=pd.Timestamp("2026-11-29"))
        compact = re.search(r'<span class="dbm-issue-mobile">(.*?)</span>', html).group(1)
        compact = unescape(re.sub(r"<[^>]+>", "", compact))
        self.assertEqual(compact, "Week 47 · Ports to 22 Nov · Routes to 29 Nov")
        desktop = re.search(r'<span class="dbm-issue-desktop">(.*?)</span>', html).group(1)
        self.assertIn("Data to 22 Nov 2026", desktop)
        self.assertIn("routes to 29 Nov 2026", desktop)


if __name__ == "__main__":
    unittest.main()
