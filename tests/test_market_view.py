"""Manual market commentary is optional, validated and safely rendered."""

import json
from pathlib import Path
import tempfile
import unittest

import dbm_style as ui
from market_view import load_market_view


class MarketViewTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / "market_view.json"
        self.content = {
            "week_of": "2026-12-07",
            "view": ["Cargo demand is firmer.", "Longer voyages absorb ships."],
            "rates": [
                {"label": "Capesize 5TC", "value": 34000, "unit": "$/day", "change_pct": 2.4},
                {"label": "Panamax 5TC", "value": 15000, "unit": "$/day", "change_pct": -1.2},
                {"label": "Supramax 10TC", "value": 12000, "unit": "$/day", "change_pct": 0},
            ],
        }

    def write(self):
        self.path.write_text(json.dumps(self.content))

    def test_missing_file_hides_the_box(self):
        self.assertIsNone(load_market_view(self.path))
        self.assertEqual(ui.market_view_html(None), "")

    def test_empty_and_blank_views_hide_the_whole_box(self):
        for lines in [[], ["", "  "]]:
            self.content["view"] = lines
            self.write()
            self.assertIsNone(load_market_view(self.path))
        self.assertEqual(ui.market_view_html({"view": []}), "")

    def test_renders_bullets_rates_units_changes_and_source(self):
        self.write()
        html = ui.market_view_html(load_market_view(self.path))
        self.assertIn("Market view · week of 7 Dec 2026", html)
        self.assertEqual(html.count("<li>"), 2)
        self.assertEqual(html.count('class="dbm-card"'), 3)
        for text in ["34,000", "15,000", "12,000", "$/day", "▲ 2.4%", "▼ 1.2%", "w/w"]:
            self.assertIn(text, html)
        self.assertIn("Baltic Exchange, as publicly reported, Friday close.", html)

    def test_rates_source_replaces_default_line(self):
        self.content["rates_source"] = "Closes of Tue 15 Dec 2026. Baltic Exchange, as reported by Trading Economics."
        self.write()
        html = ui.market_view_html(load_market_view(self.path))
        self.assertIn("Closes of Tue 15 Dec 2026.", html)
        self.assertNotIn("Friday close", html)
        self.content["rates_source"] = "  "
        self.write()
        with self.assertRaises(ValueError):
            load_market_view(self.path)

    def test_null_change_pct_hides_wow_line_and_non_integer_rate_shows_one_decimal(self):
        self.content["rates"] = [
            {"label": "C5", "value": 10.45, "unit": "$/t", "change_pct": None},
            {"label": "Capesize 5TC", "value": 34000.0, "unit": "$/day", "change_pct": 1.5},
        ]
        self.write()
        html = ui.market_view_html(load_market_view(self.path))
        self.assertIn("10.4<small>$/t</small></div></div>", html)
        self.assertIn("34,000<small>$/day</small>", html)
        self.assertEqual(html.count("w/w"), 1)

    def test_manual_edits_are_read_without_stale_caching(self):
        self.write()
        self.assertEqual(load_market_view(self.path)["rates"][0]["value"], 34000)
        self.content["rates"][0]["value"] = 35000
        self.write()
        self.assertEqual(load_market_view(self.path)["rates"][0]["value"], 35000)

    def test_commentary_and_rate_labels_are_escaped(self):
        self.content["view"] = ["<script>alert(1)</script>"]
        self.content["rates"][0]["label"] = "<b>Capesize</b>"
        self.write()
        html = ui.market_view_html(load_market_view(self.path))
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("&lt;b&gt;Capesize&lt;/b&gt;", html)

    def test_invalid_json_is_reported_instead_of_silently_hidden(self):
        self.path.write_text("{broken")
        with self.assertRaisesRegex(ValueError, "Invalid market_view.json"):
            load_market_view(self.path)

    def test_invalid_dates_and_view_types_are_reported(self):
        self.content["week_of"] = "not a date"
        self.write()
        with self.assertRaisesRegex(ValueError, "week_of"):
            load_market_view(self.path)
        self.content["view"] = "not a list"
        self.write()
        with self.assertRaisesRegex(ValueError, "list of text"):
            load_market_view(self.path)

    def test_invalid_rates_cannot_be_presented_as_real_numbers(self):
        cases = [
            ("value", ("unknown", None, True, float("nan"), float("inf"))),
            ("change_pct", ("unknown", True, float("nan"), float("inf"))),
        ]
        for field, bad_values in cases:
            for value in bad_values:
                with self.subTest(field=field, value=value):
                    original = self.content["rates"][0][field]
                    self.content["rates"][0][field] = value
                    self.write()
                    with self.assertRaisesRegex(ValueError, "finite number"):
                        load_market_view(self.path)
                    self.content["rates"][0][field] = original


if __name__ == "__main__":
    unittest.main()
