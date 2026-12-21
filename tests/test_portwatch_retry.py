"""PortWatch rate limits and 499s: wait and retry, with no network and no real sleeping."""

import contextlib
from datetime import date
import io
from pathlib import Path
import re
import unittest
from unittest.mock import patch

import data

# The exact error PortWatch returned inside a normal 200 response on 14 Dec 2026.
QUOTA_ERROR = {"error": {
    "code": 429,
    "message": "Unable to perform query. Too many requests.",
    "details": ["API calls quota exceeded (7906 request units)! maximum allowed request "
                "units (6000) per Minute. Retry after 60 sec."],
}}
# The exact error PortWatch returned inside a normal 200 response on 15 Dec 2026,
# while it was rewriting the chokepoints layer.
TOKEN_ERROR = {"error": {
    "code": 499, "message": "Token Required", "messageCode": "GWM_0003",
    "details": ["Token Required"],
}}
PAGE = {"features": [{"attributes": {"date": 1, "portid": "port955"}}]}


class FakeResponse:
    def __init__(self, payload=None, status=200, headers=None):
        self.payload, self.status_code, self.headers = payload, status, headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self.payload


class FakeSession:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), 0

    def get(self, url, params=None, timeout=None):
        self.calls += 1
        return self.responses.pop(0)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def setUpModule():
    # Weekday behaviour (5 attempts per request) unless a test starts a Tuesday budget.
    data._budget = None


def query(responses, log=None):
    session, waits = FakeSession(responses), []
    with contextlib.redirect_stderr(log if log is not None else io.StringIO()):
        result = data.portwatch_query(session, data.URL, {}, sleep=waits.append)
    return result, waits, session.calls


class RateLimitTests(unittest.TestCase):
    def test_error_inside_a_normal_response_waits_the_time_it_gives_then_succeeds(self):
        result, waits, calls = query([
            FakeResponse(QUOTA_ERROR), FakeResponse(QUOTA_ERROR), FakeResponse(PAGE),
        ])
        self.assertEqual(result, PAGE)
        self.assertEqual(waits, [60, 60])
        self.assertEqual(calls, 3)

    def test_http_429_honours_the_retry_after_header(self):
        result, waits, _ = query([
            FakeResponse(None, status=429, headers={"Retry-After": "7"}), FakeResponse(PAGE),
        ])
        self.assertEqual(result, PAGE)
        self.assertEqual(waits, [7])

    def test_too_many_requests_without_a_code_or_time_waits_the_default(self):
        error = {"error": {"message": "Too many requests."}}
        _, waits, _ = query([FakeResponse(error), FakeResponse(PAGE)])
        self.assertEqual(waits, [data.RATE_LIMIT_DEFAULT_WAIT])

    def test_a_very_long_retry_after_is_capped(self):
        _, waits, _ = query([
            FakeResponse(None, status=429, headers={"Retry-After": "3600"}), FakeResponse(PAGE),
        ])
        self.assertEqual(waits, [data.RATE_LIMIT_MAX_WAIT])

    def test_gives_up_after_5_attempts_with_a_clear_message(self):
        session, waits = FakeSession([FakeResponse(QUOTA_ERROR)] * 5), []
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(data.PortWatchRateLimited) as raised:
                data.portwatch_query(session, data.URL, {}, sleep=waits.append)
        self.assertEqual(session.calls, 5)
        self.assertEqual(waits, [60, 60, 60, 60])
        message = str(raised.exception)
        self.assertIn("Too many requests", message)
        self.assertIn("5 attempts", message)
        self.assertIn("240 seconds", message)
        self.assertIn("run the build again", message)

    def test_other_errors_fail_at_once_without_waiting(self):
        error = {"error": {"code": 400, "message": "Invalid query parameters."}}
        session, waits = FakeSession([FakeResponse(error)]), []
        with self.assertRaisesRegex(ValueError, "PortWatch returned an error"):
            data.portwatch_query(session, data.URL, {}, sleep=waits.append)
        self.assertEqual((session.calls, waits), (1, []))

    def test_the_site_downloads_use_the_retry(self):
        # download_data as the build calls it: one rate-limited page, then the data.
        session = FakeSession([FakeResponse(QUOTA_ERROR), FakeResponse(PAGE)])
        with patch.object(data, "_session", return_value=session), \
                patch.object(data.time, "sleep") as sleep, \
                contextlib.redirect_stderr(io.StringIO()):
            frame = data.download_data()
        self.assertEqual(len(frame), 1)
        sleep.assert_called_once_with(60)


class TokenRequiredTests(unittest.TestCase):
    def test_499_inside_a_normal_response_waits_the_default_then_succeeds(self):
        result, waits, calls = query([FakeResponse(TOKEN_ERROR), FakeResponse(PAGE)])
        self.assertEqual(result, PAGE)
        self.assertEqual(waits, [data.RATE_LIMIT_DEFAULT_WAIT])
        self.assertEqual(calls, 2)

    def test_http_499_status_is_retried(self):
        result, waits, _ = query([FakeResponse(None, status=499), FakeResponse(PAGE)])
        self.assertEqual(result, PAGE)
        self.assertEqual(waits, [data.RATE_LIMIT_DEFAULT_WAIT])

    def test_each_retry_logs_its_cause(self):
        log = io.StringIO()
        query([FakeResponse(TOKEN_ERROR), FakeResponse(QUOTA_ERROR), FakeResponse(PAGE)], log)
        lines = log.getvalue().splitlines()
        self.assertEqual(lines, [
            'PortWatch error 499 "Token Required"; waiting 60s before attempt 2 of 5.',
            'PortWatch error 429 "Too many requests"; waiting 60s before attempt 3 of 5.',
        ])

    def test_gives_up_after_5_attempts_with_a_clear_message(self):
        session, waits = FakeSession([FakeResponse(TOKEN_ERROR)] * 5), []
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(data.PortWatchTokenRequired) as raised:
                data.portwatch_query(session, data.URL, {}, sleep=waits.append)
        self.assertEqual(session.calls, 5)
        self.assertEqual(waits, [60, 60, 60, 60])
        message = str(raised.exception)
        self.assertIn("Token Required", message)
        self.assertIn("5 attempts", message)
        self.assertIn("240 seconds", message)
        self.assertIsInstance(raised.exception, data.PortWatchRetriesExhausted)

    def test_the_last_error_names_the_failure(self):
        session = FakeSession([FakeResponse(TOKEN_ERROR)] * 4 + [FakeResponse(QUOTA_ERROR)])
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(data.PortWatchRateLimited):
                data.portwatch_query(session, data.URL, {}, sleep=lambda _: None)

    def test_the_route_download_retries_a_499(self):
        # download_shipping_routes failed on this error in the 15 Dec 13:55 run.
        page = {"features": [{"attributes": {
            "date": 1, "portid": "chokepoint2", "portname": "Panama", "n_dry_bulk": 3}}]}
        session = FakeSession([FakeResponse(TOKEN_ERROR), FakeResponse(page)])
        with patch.object(data, "_session", return_value=session), \
                patch.object(data.time, "sleep") as sleep, \
                contextlib.redirect_stderr(io.StringIO()):
            frame = data.download_shipping_routes()
        self.assertEqual(len(frame), 1)
        sleep.assert_called_once_with(60)


class TuesdayBudgetTests(unittest.TestCase):
    """On PortWatch's release day a build keeps retrying for up to 15 minutes of waiting
    in all, shared by its requests (21 Dec 2026: the quota stayed exceeded for hours)."""

    def tearDown(self):
        data._budget = None

    def test_tuesday_gets_a_15_minute_budget_and_other_days_none(self):
        budget = data.start_retry_budget(date(2026, 12, 22))
        self.assertEqual(budget.left, 15 * 60)
        self.assertIs(data._budget, budget)
        for day in (21, 23, 27):
            self.assertIsNone(data.start_retry_budget(date(2026, 12, day)))

    def test_a_tuesday_request_keeps_trying_past_5_attempts(self):
        data.start_retry_budget(date(2026, 12, 22))
        log = io.StringIO()
        result, waits, calls = query([FakeResponse(QUOTA_ERROR)] * 9 + [FakeResponse(PAGE)], log)
        self.assertEqual(result, PAGE)
        self.assertEqual((waits, calls), ([60] * 9, 10))
        self.assertEqual(data._budget.left, 900 - 540)
        self.assertEqual(log.getvalue().splitlines()[0],
                         'PortWatch error 429 "Too many requests"; waiting 60s before '
                         'attempt 2 (Tuesday: 840s of retry waiting left).')

    def test_the_budget_is_shared_and_gives_up_when_spent(self):
        data._budget = data.WaitBudget(150)
        first, waits, _ = query([FakeResponse(QUOTA_ERROR)] * 2 + [FakeResponse(PAGE)])
        self.assertEqual((first, waits, data._budget.left), (PAGE, [60, 60], 30))
        # 30 seconds left is less than the 60 PortWatch asks for: give up at once.
        session, waits = FakeSession([FakeResponse(QUOTA_ERROR)]), []
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(data.PortWatchRateLimited) as raised:
                data.portwatch_query(session, data.URL, {}, sleep=waits.append)
        self.assertEqual((session.calls, waits), (1, []))
        self.assertIn("gave up after 1 attempt and 0 seconds", str(raised.exception))

    def test_the_budget_fits_the_build_jobs_timeout(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github" / "workflows"
                    / "build-site.yml").read_text()
        timeout = int(re.search(r"timeout-minutes:\s*(\d+)", workflow).group(1))
        # Setup, the downloads themselves and the fallback build need a few minutes more.
        self.assertGreaterEqual(timeout * 60 - data.TUESDAY_WAIT_BUDGET, 8 * 60)

    def test_each_build_starts_a_fresh_budget(self):
        import site_data
        with patch.object(data, "start_retry_budget") as start, \
                patch.object(data, "download_data", side_effect=RuntimeError("stop")):
            with self.assertRaises(RuntimeError):
                site_data.load_measures()
        start.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
