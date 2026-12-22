"""Inputs for the weekly LinkedIn graphic: the call ledger, verified BCI closes
and the checks between them. Nothing here draws; make_graphic.py does that.

Sources of truth (repo root, shared with the rest of the project):
- calls.json: every published freight call, append-only. Never edit a call
  after publication; only fill in its outcome once the scoring close is out.
- bci_closes.csv: verified BCI closes, one row per Baltic trading day, each
  with the dated Trading Economics story it came from. A blank close means the
  session is known but no verified close exists: it is never filled in.
- market_view.json: cross-checked, so the site and the graphic can't disagree
  on the benchmark.
"""

import csv
from dataclasses import dataclass
from datetime import date
from fractions import Fraction
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CALLS_FILE = ROOT / "calls.json"
CLOSES_FILE = ROOT / "bci_closes.csv"
MARKET_VIEW_FILE = ROOT / "market_view.json"

DIRECTIONS = ("Firmer", "Steady", "Softer")
BIASES = (None, "upside", "downside")
CONVICTIONS = ("low", "moderate", "high")
# A stated daily change may differ from the one recomputed from two rounded
# closes by rounding alone; anything larger points to a typo in the CSV.
STATED_CHANGE_TOLERANCE_PP = 0.1
# The graphic carries the headline drivers only; the note carries the reasoning.
MAX_DRIVER_LABEL, MAX_DRIVER_TEXT = 12, 80
CHART_MAX_SESSIONS = 20
CHART_MIN_SESSIONS = 10


@dataclass(frozen=True)
class Close:
    day: date
    value: int | None
    source_url: str
    note: str = ""


def _date(text, what):
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{what} must be a date in YYYY-MM-DD format, got {text!r}.") from error


def load_closes(path=CLOSES_FILE):
    """Read the verified closes, checking order and each stated daily change."""
    rows = []
    with open(path, newline="", encoding="utf-8") as handle:
        for number, row in enumerate(csv.DictReader(handle), start=2):
            day = _date(row.get("date"), f"bci_closes.csv line {number}: date")
            text = (row.get("bci_close") or "").strip()
            if text and (not text.isdigit() or int(text) <= 0):
                raise ValueError(f"bci_closes.csv line {number}: close must be a whole number of points.")
            value = int(text) if text else None
            url = (row.get("source_url") or "").strip()
            if value is not None and not url:
                raise ValueError(f"bci_closes.csv line {number}: every close needs its source_url.")
            if rows and day <= rows[-1].day:
                raise ValueError(f"bci_closes.csv line {number}: dates must be unique and in order.")
            stated = (row.get("stated_change_pct") or "").strip()
            previous = rows[-1] if rows else None
            if stated and value is not None and previous and previous.value is not None:
                computed = (value / previous.value - 1) * 100
                if abs(computed - float(stated)) > STATED_CHANGE_TOLERANCE_PP:
                    raise ValueError(
                        f"bci_closes.csv line {number} ({day}): {previous.value:,} to {value:,} is "
                        f"{computed:+.2f}%, but the source says {float(stated):+.1f}%. Check both closes."
                    )
            rows.append(Close(day, value, url, (row.get("note") or "").strip()))
    if not rows:
        raise ValueError("bci_closes.csv has no rows.")
    return rows


def load_ledger(path=CALLS_FILE):
    """Read and validate calls.json. Returns (closes_source, calls)."""
    content = json.loads(Path(path).read_text(encoding="utf-8"))
    calls = content.get("calls")
    if not isinstance(calls, list) or not calls:
        raise ValueError("calls.json needs a non-empty calls list.")
    source = content.get("closes_source")
    if not isinstance(source, str) or not source.strip():
        raise ValueError("calls.json needs closes_source (who reports the closes).")
    for position, call in enumerate(calls, start=1):
        _check_call(call, position)
        if position > 1 and call["published"] < calls[position - 2]["published"]:
            raise ValueError("calls.json: calls must be in publication order.")
    return source.strip(), calls


def _check_call(call, position):
    where = f"calls.json call {position}"
    if call.get("id") != position:
        raise ValueError(f"{where}: ids must run 1, 2, 3 ... in order (found {call.get('id')!r}).")
    for field in ("vessel_class", "benchmark", "benchmark_short"):
        if not isinstance(call.get(field), str) or not call[field].strip():
            raise ValueError(f"{where}: {field} must be non-empty text.")
    if call.get("direction") not in DIRECTIONS:
        raise ValueError(f"{where}: direction must be one of {', '.join(DIRECTIONS)}.")
    if call.get("bias") not in BIASES:
        raise ValueError(f"{where}: bias must be upside, downside or null.")
    if call.get("conviction") not in CONVICTIONS:
        raise ValueError(f"{where}: conviction must be one of {', '.join(CONVICTIONS)}.")
    band = call.get("neutral_band_pct")
    if type(band) not in (int, float) or not 0 < band < 100:
        raise ValueError(f"{where}: neutral_band_pct must be a number between 0 and 100.")
    horizon = call.get("horizon_trading_days")
    if type(horizon) is not int or horizon < 1:
        raise ValueError(f"{where}: horizon_trading_days must be a positive whole number.")
    call["published"] = _date(call.get("published"), f"{where}: published")
    call["scored_on"] = _date(call.get("scored_on"), f"{where}: scored_on")
    baseline = call.get("baseline")
    if not isinstance(baseline, dict):
        raise ValueError(f"{where}: baseline must have date, value, source and url.")
    baseline["date"] = _date(baseline.get("date"), f"{where}: baseline date")
    if type(baseline.get("value")) is not int or baseline["value"] <= 0:
        raise ValueError(f"{where}: baseline value must be a whole number of points.")
    if not baseline["date"] <= call["published"] or not baseline["date"] < call["scored_on"]:
        raise ValueError(f"{where}: the baseline must come before publication and scoring.")
    drivers = call.get("drivers")
    if (not isinstance(drivers, list) or not 1 <= len(drivers) <= 3
            or not all(isinstance(d, dict) and str(d.get("label", "")).strip()
                       and str(d.get("text", "")).strip() for d in drivers)):
        raise ValueError(f"{where}: drivers must be 1 to 3 items, each with a label and text.")
    for driver in drivers:
        if len(driver["label"]) > MAX_DRIVER_LABEL or len(driver["text"]) > MAX_DRIVER_TEXT:
            raise ValueError(
                f"{where}: keep driver labels to {MAX_DRIVER_LABEL} characters and texts to "
                f"{MAX_DRIVER_TEXT}; the note carries the detail ({driver['label']!r})."
            )
    outcome = call.get("outcome")
    if outcome is not None:
        if not isinstance(outcome, dict) or type(outcome.get("value")) is not int:
            raise ValueError(f"{where}: outcome must be null or have date, value, source and url.")
        outcome["date"] = _date(outcome.get("date"), f"{where}: outcome date")
        if outcome["date"] < call["scored_on"]:
            raise ValueError(f"{where}: the outcome close can't be earlier than scored_on.")
        if not str(outcome.get("url", "")).strip():
            raise ValueError(f"{where}: the outcome needs its source url.")


def thresholds(baseline, band_pct):
    """Whole-point Steady range: Steady is within +/-band of the baseline,
    inclusive. Exact fractions, so a boundary never shifts on rounding."""
    band = Fraction(str(band_pct)) / 100
    lower = Fraction(baseline) * (1 - band)
    upper = Fraction(baseline) * (1 + band)
    return math.ceil(lower), math.floor(upper)


def outcome_direction(baseline, value, band_pct):
    move = (Fraction(value) - baseline) / baseline * 100
    band = Fraction(str(band_pct))
    if move > band:
        return "Firmer"
    if move < -band:
        return "Softer"
    return "Steady"


def score(call):
    """Status of a call: pending, correct, incorrect or unscorable."""
    if call.get("unscorable_reason"):
        return {"status": "unscorable", "reason": call["unscorable_reason"]}
    outcome = call.get("outcome")
    if outcome is None:
        return {"status": "pending"}
    base = call["baseline"]["value"]
    result = outcome_direction(base, outcome["value"], call["neutral_band_pct"])
    return {
        "status": "correct" if result == call["direction"] else "incorrect",
        "result": result,
        "move_pct": (outcome["value"] / base - 1) * 100,
    }


def chart_window(closes, end, max_sessions=CHART_MAX_SESSIONS, min_sessions=CHART_MIN_SESSIONS):
    """The sessions to chart, ending on the baseline date.

    Up to max_sessions. If a session in that span has no verified close, the
    window starts after it, provided min_sessions remain; otherwise the gap
    stays and the line is broken there. Never interpolated."""
    rows = [row for row in closes if row.day <= end]
    if not rows or rows[-1].day != end or rows[-1].value is None:
        raise ValueError(f"bci_closes.csv has no close for the baseline date {end}.")
    window = rows[-max_sessions:]
    gaps = [i for i, row in enumerate(window) if row.value is None]
    if gaps and len(window) - gaps[-1] - 1 >= min_sessions:
        window = window[gaps[-1] + 1:]
    elif len(window) > min_sessions + 2 and window[1].value is None:
        # A lone close before a gap would show as a stray dot: start after it.
        window = window[2:]
    return window


def y_scale(values, min_span_pct=15, pad_pct=8):
    """Axis limits and ticks. The axis always spans at least min_span_pct of
    the level shown, so a quiet week can't look like a collapse."""
    lo, hi = min(values), max(values)
    middle = (lo + hi) / 2
    span = max(hi - lo, middle * min_span_pct / 100)
    lo, hi = middle - span / 2, middle + span / 2
    lo -= span * pad_pct / 100
    hi += span * pad_pct / 100
    for step in (10, 25, 50, 100, 250, 500, 1000, 2500, 5000):
        if (hi - lo) / step <= 4:
            break
    bottom = math.floor(lo / step) * step
    top = math.ceil(hi / step) * step
    ticks = list(range(int(bottom), int(top) + 1, int(step)))
    return bottom, top, ticks


def points(value):
    return f"{value:,}"


def day_month(day, long=False):
    return f"{day.day} {day.strftime('%B' if long else '%b')}"


def date_range(start, end):
    """'15–22 December 2026', '30 November – 7 December 2026' or across years in full."""
    if start.year != end.year:
        return f"{day_month(start, True)} {start.year} – {day_month(end, True)} {end.year}"
    if start.month != end.month:
        return f"{day_month(start, True)} – {day_month(end, True)} {end.year}"
    return f"{start.day}–{end.day} {end.strftime('%B')} {end.year}"


def _cross_check_market_view(call, path):
    """market_view.json feeds the site. If it covers this edition's week and
    quotes the benchmark, it must agree with the call's baseline."""
    try:
        view = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return "market_view.json not found; skipped the cross-check."
    week_of = _date(view.get("week_of"), "market_view.json week_of")
    if week_of.isocalendar()[:2] != call["published"].isocalendar()[:2]:
        return f"market_view.json is for the week of {week_of}; skipped the cross-check."
    for rate in view.get("rates", []):
        if rate.get("label") == call["benchmark"] and rate.get("value") != call["baseline"]["value"]:
            raise ValueError(
                f"market_view.json shows {call['benchmark']} {rate.get('value')}, but call "
                f"{call['id']}'s baseline is {call['baseline']['value']}. Make them agree first."
            )
    return None


def edition(call_id=None, calls_path=CALLS_FILE, closes_path=CLOSES_FILE,
            market_view_path=MARKET_VIEW_FILE):
    """Everything the template shows for one edition (default: the latest call)."""
    closes_source, calls = load_ledger(calls_path)
    call = calls[-1] if call_id is None else next((c for c in calls if c["id"] == call_id), None)
    if call is None:
        raise ValueError(f"calls.json has no call {call_id}.")
    closes = load_closes(closes_path)
    base = call["baseline"]
    close_on_base = next((row for row in closes if row.day == base["date"]), None)
    if close_on_base is None or close_on_base.value != base["value"]:
        found = "none" if close_on_base is None else points(close_on_base.value)
        raise ValueError(
            f"Call {call['id']}'s baseline is {points(base['value'])} on {base['date']}, "
            f"but bci_closes.csv has {found} for that date."
        )
    warning = _cross_check_market_view(call, market_view_path)
    low, high = thresholds(base["value"], call["neutral_band_pct"])
    window = chart_window(closes, base["date"])
    iso_year, week, _ = call["published"].isocalendar()
    previous = calls[call["id"] - 2] if call["id"] > 1 else None
    return {
        "call": call,
        "year": iso_year,
        "week": week,
        "steady_low": low,
        "steady_high": high,
        "window": window,
        "closes_source": closes_source,
        "previous": None if previous is None else {"call": previous, **score(previous)},
        "warning": warning,
    }
