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
from PIL import Image

import dbm_style as ui
from build_site import FAVICON_ICO, FAVICONS, build, render_page, sections_metadata
from site_data import (
    CHART_WINDOW_DAYS, YEAR_SHIFT_DAYS, Measure, export_snapshot,
    trailing_daily_series, trailing_reading,
)


class Document(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


class StaticSiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        index = pd.date_range("2025-01-01", "2026-12-04", freq="D")
        daily = pd.Series(range(100, 100 + len(index)), index=index, dtype=float)
        weekly = daily.rolling(7, min_periods=7).sum()
        average = (daily.rolling(28, min_periods=28).sum() / 1_000_000) / 4.0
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
        self.assertEqual(anchors, {"iron-ore", "coal", "china", "routes", "tonnage-watch"})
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
            "Dry bulk shipping, on the record. "
            "A weekly dry bulk freight view, with the port and route data behind it.",
        )
        self.assertEqual(meta["twitter:description"], meta["og:description"])

    def test_new_brand_and_all_four_favicon_sizes_are_in_the_page(self):
        self.assertIn("<title>Dry Cargo Ledger</title>", self.html)
        self.assertEqual(self.html.count('class="dbm-word">Dry Cargo Ledger</span>'), 2)
        self.assertNotIn("Dry Bulk Monitor", self.html)
        self.assertNotIn("dbm-favicon", self.html)
        links = [
            attrs for tag, attrs in self.document.tags
            if tag == "link" and "icon" in attrs.get("rel", "")
        ]
        self.assertEqual(
            (links[0]["rel"], links[0]["href"], links[0]["sizes"]),
            ("icon", FAVICON_ICO, "16x16 32x32 48x48"),
        )
        self.assertEqual({attrs["sizes"]: attrs["href"] for attrs in links[1:]}, {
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
                "tonnage_site.load_snapshot", return_value=None,
            ), patch(
                "build_site.render_og",
                side_effect=lambda average, destination: destination.write_bytes(b"test image"),
            ):
                build(output)
            self.assertFalse(list(output.glob("dbm-favicon*")))
            for obsolete in ["dcl-favicon.png", "dcl-icon-old.svg"]:
                self.assertFalse((output / obsolete).exists())
            self.assertEqual((output / "keep.txt").read_text(), "Keep unrelated files.")
            for favicon in FAVICONS:
                self.assertEqual((output / favicon.name).read_bytes(), favicon.read_bytes())
            # The stale favicon.ico is replaced by one packed from the brand PNGs.
            with Image.open(output / FAVICON_ICO) as ico:
                self.assertEqual(ico.format, "ICO")
                self.assertEqual(ico.info["sizes"], {(16, 16), (32, 32), (48, 48)})
                for size in (16, 32):
                    brand = next(f for f in FAVICONS if f.stem.endswith(f"-{size}"))
                    with Image.open(brand) as expected:
                        self.assertEqual(
                            ico.ico.getimage((size, size)).convert("RGB").tobytes(),
                            expected.convert("RGB").tobytes(),
                        )

    def test_final_brand_artwork_exists_and_tagline_comes_from_brand_settings(self):
        for asset in [ui.FAVICON, ui.ICON, ui.ICON_PNG, *FAVICONS]:
            self.assertTrue(asset.is_file(), str(asset))
        self.assertIn('class="dbm-tagline">' + ui.BRAND["tagline"], self.html)
        self.assertIn(ui.ICON.read_text().split('<g ', 1)[1], self.html)
        with patch.dict(ui.BRAND, {"tagline": "A replacement brand tagline."}):
            html = render_page(self.measures, self.snapshot, self.updated)
        self.assertIn('class="dbm-tagline">A replacement brand tagline.', html)
        self.assertIn(
            'content="A replacement brand tagline. A weekly dry bulk freight view, with the port and route data behind it."',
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
        self.assertIn("Page refreshed 4 Dec 2026 at 12:30 UTC", self.html)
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
            self.assertGreater(len(rows), YEAR_SHIFT_DAYS)
            self.assertEqual(len(series["displayed_weeks"]), CHART_WINDOW_DAYS)
            self.assertIsNone(rows[0]["four_week_average"])
            self.assertEqual(
                rows[-1]["year_earlier_four_week_average"],
                rows[-1 - YEAR_SHIFT_DAYS]["four_week_average"],
            )
            latest = rows[-1]
            self.assertAlmostEqual(
                latest["year_on_year_pct"],
                (latest["four_week_average"] / latest["year_earlier_four_week_average"] - 1) * 100,
            )
            self.assertAlmostEqual(
                latest["week_on_week_pct"],
                (latest["weekly_total"] / rows[-8]["weekly_total"] - 1) * 100,
            )
            self.assertEqual(series["latest"]["week_ending"], rows[-1]["week_ending"])

    def test_partial_upload_guard_drops_only_under_half_of_prior_14_day_median(self):
        dates = pd.date_range("2026-11-01", periods=20, freq="D")
        values = [100.0] * 19 + [49.0]
        frame = pd.DataFrame({"date": dates, "imports": values})
        series, anchor = trailing_daily_series(frame, "imports")
        self.assertEqual(anchor, dates[-2])
        self.assertEqual(len(series), 19)

        frame_ok = pd.DataFrame({"date": dates, "imports": [100.0] * 19 + [50.0]})
        series_ok, anchor_ok = trailing_daily_series(frame_ok, "imports")
        self.assertEqual(anchor_ok, dates[-1])
        self.assertEqual(len(series_ok), 20)

        # Chokepoint transit counts skip the partial-day check and keep the latest date.
        series_route, anchor_route = trailing_daily_series(
            frame, "imports", drop_partial_latest=False,
        )
        self.assertEqual(anchor_route, dates[-1])
        self.assertEqual(len(series_route), 20)

    def test_trailing_reading_uses_28d_rate_364d_yoy_and_7d_wow(self):
        dates = pd.date_range("2025-01-01", "2026-12-04", freq="D")
        daily = pd.Series(100.0, index=dates)
        daily.iloc[-7:] = 200.0
        item = Measure(
            "test", "Test",
            (daily.rolling(28, min_periods=28).sum() / 1.0) / 4.0,
            daily.rolling(7, min_periods=7).sum(),
            dates[-1], unit="ships", decimals=0,
        )
        rate, yoy, wow = trailing_reading(item)
        # Last 28 days = 21*100 + 7*200 = 3500 -> /4 = 875; year earlier = 2800/4 = 700
        self.assertAlmostEqual(rate, 875.0)
        self.assertAlmostEqual(yoy, (875.0 / 700.0 - 1) * 100)
        # Last 7 days = 1400 vs previous 7 days = 700 -> +100%
        self.assertAlmostEqual(wow, 100.0)

    def test_headlines_lead_with_the_year_on_year_move_whatever_the_last_7_days_did(self):
        # 21 Dec 2026: Hay Point -9.3% y/y but +10.8% on the last 7 days, and Panama -39.3%
        # y/y but +23.8% (26 vs 21 transits) used to headline as "up ... on last week".
        self.assertEqual(ui.finding("Hay Point coal exports", -9.3),
                         "Hay Point coal exports are tracking about 9% below a year ago")
        self.assertEqual(ui.finding("Panama bulker transits", -39.3),
                         "Panama bulker transits are tracking about 39% below a year ago")
        self.assertEqual(ui.finding("Pilbara iron ore exports", 0.4),
                         "Pilbara iron ore exports are level with a year ago")
        self.assertEqual(ui.finding("China's dry bulk imports", float("nan")),
                         "China's dry bulk imports")
        measures = self.measures.copy()
        weekly = measures["hay_point"].weekly.copy()
        weekly.iloc[-1] = weekly.iloc[-8] * 3        # last 7 days +200% on the previous 7
        measures["hay_point"] = replace(measures["hay_point"], weekly=weekly)
        _, _, wow = trailing_reading(measures["hay_point"])
        self.assertGreater(wow, 10)
        for section in sections_metadata(measures):
            self.assertNotIn("last week", section["headline"])
            self.assertNotIn("previous 7", section["headline"])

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
                    average.iloc[-1] = 100 * (1 + change / 100)
                    weekly = pd.Series(100.0, index=measures[key].weekly.index)
                    measures[key] = replace(measures[key], average=average, weekly=weekly)
                self.assertTrue(
                    sections_metadata(measures)[-1]["headline"].startswith(expected + " bulker transits"),
                )

    def test_trailing_masthead_and_subtitles_drop_week_number_and_incomplete_note(self):
        html = ui.masthead_html(
            pd.Timestamp("2026-12-04"), routes_to=pd.Timestamp("2026-12-06"), show_week=False,
        )
        compact = re.search(r'<span class="dbm-issue-mobile">(.*?)</span>', html).group(1)
        compact = unescape(re.sub(r"<[^>]+>", "", compact))
        self.assertEqual(compact, "Ports to 4 Dec · routes to 6 Dec")
        desktop = re.search(r'<span class="dbm-issue-desktop">(.*?)</span>', html).group(1)
        desktop_text = unescape(re.sub(r"<[^>]+>", "", desktop))
        self.assertIn("Ports to 4 Dec 2026", desktop_text)
        self.assertIn("routes to 6 Dec 2026", desktop_text)
        self.assertNotIn("Week ", desktop_text)
        self.assertNotIn("Week ", compact)
        self.assertIn("Rolling 28 days, weekly rate", self.html)
        self.assertNotIn("Four-week averages", self.html)
        self.assertNotIn("4-week averages", self.html)
        self.assertNotIn("Incomplete weeks are excluded", self.html)
        self.assertIn("Data to 4 Dec 2026", self.html)
        self.assertIn("Last 7 days:", self.html)
        self.assertIn("vs previous 7 days)", self.html)
        self.assertIn("Panama bulker transits", self.html)
        self.assertIn("Bulker transits per week", self.html)
        self.assertEqual(self.html.count(
            "Bulkers of all sizes, laden and in ballast. Capesizes can't transit Panama fully laden."
        ), 1)

    def test_iron_ore_shows_both_dates_when_pilbara_and_brazil_differ(self):
        # 22 Dec 2026: Pilbara ran to 18 Dec, Brazil only to 17 Dec.
        measures = dict(self.measures)
        measures["pilbara"] = replace(measures["pilbara"], daily_data_to=pd.Timestamp("2026-12-18"))
        measures["brazil"] = replace(measures["brazil"], daily_data_to=pd.Timestamp("2026-12-17"))
        self.assertIn("Pilbara to 18 Dec 2026, Brazil to 17 Dec 2026", sections_metadata(measures)[0]["dek"])

    def test_iron_ore_captions_say_what_the_ports_are(self):
        for line in ("Exports from Port Hedland, Dampier and Port Walcott",
                     "Exports from Tubarao, Itaqui and Itaguai"):
            self.assertEqual(self.html.count(line), 1)

    def test_release_note_sits_between_the_glance_cards_and_the_first_section(self):
        note = "PortWatch updates on Tuesdays. Port data runs about four days behind the release, route data about two."
        self.assertEqual(self.html.count(note), 1)
        self.assertLess(self.html.index("At a glance"), self.html.index(note))
        self.assertLess(self.html.index(note), self.html.index('id="iron-ore"'))

    def test_page_copy_has_no_em_dashes_or_removed_claims(self):
        self.assertNotIn("\u2014", self.html)
        for claim in ("10-15%", "customs", "support rates", "healthier demand",
                      "cannot fit through Panama", "vessel positions", "Live AIS", "This week at a glance"):
            self.assertNotIn(claim, self.html)


if __name__ == "__main__":
    unittest.main()
