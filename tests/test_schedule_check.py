"""schedule_check.py: cron slots and the run summary, with no network."""

from datetime import datetime, timedelta, timezone
import unittest

import schedule_check as sc

UTC = timezone.utc
MONDAY = datetime(2026, 12, 14, tzinfo=UTC)
TUESDAY = datetime(2026, 12, 15, tzinfo=UTC)
DAY = timedelta(days=1)


def crons(workflow):
    return sc.workflow_crons(sc.ROOT / ".github" / "workflows" / workflow)


TONNAGE_NAME, TONNAGE_EVENT, TONNAGE_CRONS = sc.WORKFLOWS["tonnage-watch.yml"]


class SlotTests(unittest.TestCase):
    def test_crons_are_read_from_the_workflow_files(self):
        self.assertIn("23 15,17,19,21 * * 2", crons("build-site.yml"))

    def test_tonnage_watch_has_no_github_schedule_and_an_hourly_timer(self):
        # cron-job.org starts it through workflow_dispatch, so a GitHub schedule as well
        # would run it twice.
        self.assertEqual(crons("tonnage-watch.yml"), [])
        self.assertEqual(TONNAGE_EVENT, "workflow_dispatch")
        day = sc.slots(TONNAGE_CRONS, MONDAY, MONDAY + DAY)
        self.assertEqual(len(day), 24)
        self.assertTrue(all(s.minute == 11 for s in day))

    def test_site_build_has_3_slots_on_monday_and_7_on_tuesday(self):
        monday = sc.slots(crons("build-site.yml"), MONDAY, MONDAY + DAY)
        tuesday = sc.slots(crons("build-site.yml"), TUESDAY, TUESDAY + DAY)
        self.assertEqual([f"{s:%H:%M}" for s in monday], ["06:17", "14:07", "18:17"])
        self.assertEqual(
            [f"{s:%H:%M}" for s in tuesday],
            ["06:17", "14:07", "15:23", "17:23", "18:17", "19:23", "21:23"],
        )
        self.assertTrue(all(s.minute != 0 for s in tuesday))

    def test_cron_fields(self):
        self.assertEqual(sc._field("*/15", 0, 59), {0, 15, 30, 45})
        self.assertEqual(sc._field("1-3,7", 0, 23), {1, 2, 3, 7})
        sunday = datetime(2026, 12, 13, 9, 0, tzinfo=UTC)
        self.assertTrue(sc.matches(sc.parse_cron("0 9 * * 7"), sunday))
        self.assertTrue(sc.matches(sc.parse_cron("0 9 * * 0"), sunday))
        self.assertFalse(sc.matches(sc.parse_cron("0 9 * * 1"), sunday))


class SummaryTests(unittest.TestCase):
    def test_counts_fired_runs_gaps_and_lateness(self):
        runs = [
            {"event": "schedule", "conclusion": "success", "createdAt": "2026-12-14T07:52:59Z"},
            {"event": "push", "conclusion": "failure", "createdAt": "2026-12-14T17:43:50Z"},
            {"event": "schedule", "conclusion": "success", "createdAt": "2026-12-13T21:34:35Z"},
        ]
        text = sc.summarise("Build static site", crons("build-site.yml"), runs, MONDAY, MONDAY + DAY)
        self.assertIn("scheduled slots: 3 | scheduled runs fired: 1 (33%) | manual or push runs: 1", text)
        self.assertIn("1 failure, 1 success", text)
        self.assertIn("longest gap without a run: 9h50m (14 Dec 07:52 to 14 Dec 17:43)", text)
        self.assertIn("Mon 07:52 (+1h35m after the 06:17 slot)", text)
        self.assertIn("slots with no scheduled run since: 2 (Mon 14:07, Mon 18:17)", text)

    def test_no_runs_at_all(self):
        text = sc.summarise("Build static site", crons("build-site.yml"), [], MONDAY, MONDAY + DAY)
        self.assertIn("scheduled slots: 3 | scheduled runs fired: 0 (0%)", text)
        self.assertIn("results: no runs", text)
        self.assertIn("longest gap without a run: 24h00m", text)
        self.assertTrue(text.endswith("slots with no scheduled run since: 3 (Mon 06:17, Mon 14:07, Mon 18:17)"), text)

    def test_late_runs_from_before_the_window_do_not_hide_a_skipped_slot(self):
        # 20 to 21 Dec 2026: runs started 3 to 6 hours late and Monday's 06:17 slot got
        # none, yet three runs fell in the 24-hour window, which once read as 100%.
        def run(at):
            return {"event": "schedule", "conclusion": "success", "createdAt": at}

        runs = [run("2026-12-20T12:15:17Z"), run("2026-12-20T18:16:43Z"),
                run("2026-12-20T21:35:52Z"), run("2026-12-21T15:18:42Z")]
        start = datetime(2026, 12, 20, 18, 13, tzinfo=UTC)
        text = sc.summarise("Build static site", crons("build-site.yml"), runs, start, start + DAY)
        self.assertIn("scheduled slots: 3 | scheduled runs fired: 2 (67%)", text)
        self.assertIn("slots skipped (no scheduled run): 1 (Mon 06:17)", text)
        self.assertIn("slots with no scheduled run since: 0", text)
        self.assertIn("Sun 21:35 (+3h18m after the 18:17 slot); Mon 15:18 (+1h11m after the 14:07 slot)", text)

    def test_a_run_later_than_the_next_slot_is_not_a_skip(self):
        # The 06:17 run starts after the 14:07 slot; the 14:07 run comes later still.
        runs = [
            {"event": "schedule", "conclusion": "success", "createdAt": "2026-12-14T15:00:00Z"},
            {"event": "schedule", "conclusion": "success", "createdAt": "2026-12-14T18:00:00Z"},
        ]
        end = MONDAY + timedelta(hours=18, minutes=10)
        text = sc.summarise("Build static site", crons("build-site.yml"), runs, MONDAY, end)
        self.assertIn("scheduled slots: 2 | scheduled runs fired: 2 (100%)", text)
        self.assertIn("slots skipped (no scheduled run): 0", text)

    def test_tonnage_watch_counts_timer_runs_against_the_hourly_slots(self):
        runs = [
            {"event": "workflow_dispatch", "conclusion": "success", "createdAt": "2026-12-14T00:11:20Z"},
            {"event": "workflow_dispatch", "conclusion": "success", "createdAt": "2026-12-14T01:11:05Z"},
            {"event": "schedule", "conclusion": "success", "createdAt": "2026-12-14T01:30:00Z"},
        ]
        text = sc.summarise(TONNAGE_NAME, TONNAGE_CRONS, runs, MONDAY, MONDAY + timedelta(hours=3),
                            TONNAGE_EVENT)
        self.assertIn("timer slots: 3 | timer runs fired: 2 (67%) | other runs: 1", text)
        self.assertIn("results: 3 success", text)
        self.assertTrue(text.endswith("slots with no timer run since: 1 (Mon 02:11)"), text)


if __name__ == "__main__":
    unittest.main()
