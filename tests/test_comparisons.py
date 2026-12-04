"""Regression checks for weekly chart alignment and displayed comparisons."""

import unittest

import pandas as pd

import dbm_style as ui
from charts import comparison_chart
from data import reading, weekly_comparison


class WeeklyComparisonTests(unittest.TestCase):
    def setUp(self):
        index = pd.date_range("2024-01-07", "2026-11-29", freq="W-SUN")
        self.series = pd.Series(range(1, len(index) + 1), index=index, dtype=float)

    def test_baseline_is_exactly_52_weeks_earlier(self):
        comparison = weekly_comparison(self.series)
        latest = comparison.index[-1]
        self.assertEqual(
            comparison.loc[latest, "earlier"],
            self.series.loc[latest - pd.Timedelta(weeks=52)],
        )

    def test_missing_weeks_do_not_turn_into_a_row_based_shift(self):
        missing = self.series.index[-70]
        comparison = weekly_comparison(self.series.drop(missing))
        self.assertTrue(pd.isna(comparison.loc[missing, "current"]))
        self.assertTrue(pd.isna(
            comparison.loc[missing + pd.Timedelta(weeks=52), "earlier"]
        ))
        latest = comparison.index[-1]
        self.assertEqual(
            comparison.loc[latest, "earlier"],
            self.series.loc[latest - pd.Timedelta(weeks=52)],
        )

    def test_cards_use_the_chart_baseline_at_the_latest_date(self):
        figure = comparison_chart(self.series, "Test weekly series")
        current, prior = figure.data
        latest, yoy, _ = reading(self.series)
        self.assertEqual(list(current.x), list(prior.x))
        self.assertEqual(len(current.x), 26)
        self.assertEqual(latest, current.y[-1])
        self.assertAlmostEqual(yoy, (current.y[-1] / prior.y[-1] - 1) * 100)

    def test_all_axes_end_at_the_latest_week_with_four_horizontal_ticks(self):
        figure = comparison_chart(self.series, "Test weekly series")
        ui.style_fig(figure, unit="ships", decimals=0)
        self.assertEqual(figure.layout.xaxis.range[-1], figure.data[0].x[-1])
        self.assertEqual(figure.layout.xaxis.range[0], figure.data[0].x[0])
        self.assertEqual(figure.layout.xaxis.tickangle, 0)
        self.assertEqual(len(figure.layout.xaxis.tickvals), 4)
        self.assertFalse(figure.layout.xaxis.autorange)

    def test_missing_history_is_not_invented(self):
        _, yoy, _ = reading(self.series.tail(26))
        self.assertIsNone(yoy)


if __name__ == "__main__":
    unittest.main()
