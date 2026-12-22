"""The LinkedIn graphic's inputs: call rules, verified closes, chart window.
Rendering needs Chrome, so it isn't tested here; build_html is."""

from datetime import date
import json
from pathlib import Path
import tempfile
import unittest

from graphics import graphic_data as gd
from graphics import make_graphic as mg

ROOT = Path(__file__).resolve().parent.parent


class CallRuleTests(unittest.TestCase):
    def test_call_one_thresholds_match_the_published_rules(self):
        # CLAUDE.md, Call 1: Steady from 4,825 to 5,331 around 5,078.
        self.assertEqual(gd.thresholds(5078, 5), (4825, 5331))

    def test_band_edges_are_inclusive_for_steady(self):
        self.assertEqual(gd.outcome_direction(1000, 1050, 5), "Steady")
        self.assertEqual(gd.outcome_direction(1000, 950, 5), "Steady")
        self.assertEqual(gd.outcome_direction(1000, 1051, 5), "Firmer")
        self.assertEqual(gd.outcome_direction(1000, 949, 5), "Softer")
        self.assertEqual(gd.outcome_direction(5078, 5331, 5), "Steady")
        self.assertEqual(gd.outcome_direction(5078, 5332, 5), "Firmer")
        self.assertEqual(gd.outcome_direction(5078, 4825, 5), "Steady")
        self.assertEqual(gd.outcome_direction(5078, 4824, 5), "Softer")

    def test_score_statuses(self):
        call = {"direction": "Steady", "neutral_band_pct": 5, "baseline": {"value": 5078}, "outcome": None}
        self.assertEqual(gd.score(call)["status"], "pending")
        call["outcome"] = {"value": 4990}
        self.assertEqual(gd.score(call)["status"], "correct")
        call["outcome"] = {"value": 4800}
        scored = gd.score(call)
        self.assertEqual((scored["status"], scored["result"]), ("incorrect", "Softer"))
        call["unscorable_reason"] = "No close published."
        self.assertEqual(gd.score(call)["status"], "unscorable")


class ClosesTests(unittest.TestCase):
    def write(self, text):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "closes.csv"
        path.write_text("date,bci_close,stated_change_pct,source_url,note\n" + text)
        return path

    def test_repo_closes_are_consistent_with_their_sources(self):
        closes = gd.load_closes(ROOT / "bci_closes.csv")
        # Loading checks order and every stated change; Call 1's baseline must stay as published.
        baseline = next(c for c in closes if c.day == date(2026, 12, 15))
        self.assertEqual(baseline.value, 5078)

    def test_a_typo_is_caught_by_the_stated_change(self):
        path = self.write("2026-12-14,5082,0.2,https://a,\n2026-12-15,5087,-0.1,https://b,\n")
        with self.assertRaisesRegex(ValueError, "Check both closes"):
            gd.load_closes(path)

    def test_a_close_needs_a_source(self):
        with self.assertRaisesRegex(ValueError, "source_url"):
            gd.load_closes(self.write("2026-12-15,5078,,,\n"))

    def test_dates_must_be_in_order(self):
        with self.assertRaisesRegex(ValueError, "in order"):
            gd.load_closes(self.write("2026-12-15,5078,,https://a,\n2026-12-14,5082,,https://b,\n"))


class ChartWindowTests(unittest.TestCase):
    def rows(self, values):
        start = date(2026, 11, 1).toordinal()
        return [gd.Close(date.fromordinal(start + i), v, "https://x") for i, v in enumerate(values)]

    def test_window_starts_after_a_gap_when_enough_sessions_remain(self):
        rows = self.rows([1] * 5 + [None] + [2] * 13)
        window = gd.chart_window(rows, rows[-1].day)
        self.assertEqual(len(window), 13)
        self.assertTrue(all(row.value == 2 for row in window))

    def test_gap_is_kept_not_filled_when_too_few_sessions_remain(self):
        rows = self.rows([1] * 5 + [None] + [2] * 6)
        window = gd.chart_window(rows, rows[-1].day)
        self.assertEqual(len(window), 12)
        self.assertIsNone(window[5].value)

    def test_lone_close_before_a_gap_is_not_charted(self):
        rows = self.rows([1, None] + [2] * 13 + [None] + [3] * 4)
        window = gd.chart_window(rows, rows[-1].day)
        self.assertEqual(len(window), 18)
        self.assertEqual(sum(row.value is None for row in window), 1)

    def test_window_ends_on_the_baseline_even_with_later_closes(self):
        rows = self.rows([1, 2, 3, 4])
        self.assertEqual(gd.chart_window(rows, rows[2].day)[-1], rows[2])

    def test_axis_never_magnifies_a_quiet_week(self):
        bottom, top, ticks = gd.y_scale([5070, 5080])
        self.assertGreaterEqual(top - bottom, 5075 * 0.15)
        self.assertLessEqual(len(ticks), 7)


class FormatTests(unittest.TestCase):
    def test_date_ranges(self):
        self.assertEqual(gd.date_range(date(2026, 12, 15), date(2026, 12, 22)), "15–22 December 2026")
        self.assertEqual(gd.date_range(date(2026, 11, 30), date(2026, 12, 7)), "30 November – 7 December 2026")
        self.assertEqual(gd.date_range(date(2026, 12, 29), date(2027, 1, 6)),
                         "29 December 2026 – 6 January 2027")

    def test_export_names_keep_editions_apart(self):
        self.assertEqual(mg.export_name(2026, 51), "dcl-2026-w51.png")
        self.assertEqual(mg.export_name(2027, 2), "dcl-2027-w02.png")


class EditionTests(unittest.TestCase):
    def test_week_51_edition_from_the_repo_files(self):
        # The live market_view.json moves on each week, so pin Week 51's here.
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        view = Path(folder.name) / "market_view.json"
        view.write_text(json.dumps({"week_of": "2026-12-14", "rates": [
            {"label": "Baltic Capesize Index", "value": 5078, "unit": "pts", "change_pct": None}]}))
        data = gd.edition(1, market_view_path=view)
        self.assertEqual((data["year"], data["week"]), (2026, 51))
        self.assertEqual((data["steady_low"], data["steady_high"]), (4825, 5331))
        self.assertIsNone(data["previous"])
        self.assertIsNone(data["warning"])
        html = mg.build_html(data)
        for text in ("Steady, downside bias.", "Low conviction", "15–22 December 2026", "5,078",
                     "4,825–5,331", "22 Dec", "drycargoledger.com"):
            self.assertIn(text, html)
        self.assertNotIn("Last call", html)
        self.assertNotIn("Gormley", html)

    def test_market_view_must_agree_with_the_baseline(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        view = Path(folder.name) / "market_view.json"
        view.write_text(json.dumps({"week_of": "2026-12-14", "rates": [
            {"label": "Baltic Capesize Index", "value": 5100, "unit": "pts", "change_pct": None}]}))
        with self.assertRaisesRegex(ValueError, "Make them agree"):
            gd.edition(1, market_view_path=view)


if __name__ == "__main__":
    unittest.main()
