"""How reliably the timed workflows ran: runs that fired vs slots scheduled.

Run:  python schedule_check.py            (last 24 hours)
      python schedule_check.py --hours 48
Needs the GitHub CLI (`gh`), signed in. All times UTC.

The site build runs on GitHub's own schedule: its cron lines are read from the workflow
file, so this stays right if they change. Tonnage watch has no GitHub schedule: an
outside timer (cron-job.org) starts it through the workflow_dispatch API, so its slots
are that timer's and its runs are workflow_dispatch runs. A dispatch started by hand
counts as a timer run too.
"""

import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
# Workflow file: (name, event that starts its timed runs, outside timer's cron or None).
# None means GitHub's schedule, read from the workflow file. cron-job.org calls Tonnage
# watch every hour at minute 11 (Europe/London, which is minute 11 UTC all year).
WORKFLOWS = {
    "tonnage-watch.yml": ("Tonnage watch (Panama)", "workflow_dispatch", ["11 * * * *"]),
    "build-site.yml": ("Build static site", "schedule", None),
}


def _field(spec: str, low: int, high: int) -> set[int]:
    """One cron field (*, n, a-b, a,b, */n, a-b/n) as a set of values."""
    values = set()
    for part in spec.split(","):
        part, _, step = part.partition("/")
        if part == "*":
            start, end = low, high
        elif "-" in part:
            start, end = (int(x) for x in part.split("-"))
        else:
            start = end = int(part)
        values.update(range(start, end + 1, int(step) if step else 1))
    return values


def parse_cron(expression: str):
    minute, hour, day, month, weekday = expression.split()
    days = _field(weekday, 0, 7)
    if 7 in days:
        days = (days - {7}) | {0}
    return (_field(minute, 0, 59), _field(hour, 0, 23), _field(day, 1, 31),
            _field(month, 1, 12), days, day == "*", weekday == "*")


def matches(cron, moment: datetime) -> bool:
    minutes, hours, days, months, weekdays, any_day, any_weekday = cron
    if moment.minute not in minutes or moment.hour not in hours or moment.month not in months:
        return False
    cron_weekday = (moment.weekday() + 1) % 7          # cron: Sunday = 0
    if any_day and any_weekday:
        return True
    if any_day:
        return cron_weekday in weekdays
    if any_weekday:
        return moment.day in days
    return moment.day in days or cron_weekday in weekdays   # cron's OR rule


def workflow_crons(path: Path) -> list[str]:
    return re.findall(r'^\s*-\s*cron:\s*["\']([^"\']+)["\']', path.read_text(), re.MULTILINE)


def slots(crons: list[str], start: datetime, end: datetime) -> list[datetime]:
    """Every scheduled minute in [start, end)."""
    parsed = [parse_cron(c) for c in crons]
    moment = start.replace(second=0, microsecond=0)
    if moment < start:
        moment += timedelta(minutes=1)
    found = []
    while moment < end:
        if any(matches(cron, moment) for cron in parsed):
            found.append(moment)
        moment += timedelta(minutes=1)
    return found


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _duration(delta: timedelta) -> str:
    minutes = int(delta.total_seconds() // 60)
    return f"{minutes // 60}h{minutes % 60:02d}m" if minutes >= 60 else f"{minutes}m"


# How far back to pair runs with slots, so a run early in the window that belongs to a
# slot before it is paired with that slot and not counted for one in the window.
LOOKBACK = timedelta(days=1)


def pair_runs(slot_times: list[datetime], run_times: list[datetime]) -> dict[datetime, datetime]:
    """Pair each run with a slot: {slot: run start}. GitHub does not say which slot a
    run was for, so each run, in start order, takes the latest slot at or before it that
    has no run yet. A run that starts after the next slot is due still leaves exactly one
    slot without a run, so the count of slots with no run is right even when the
    pairing of a single run is a guess. The paired slots and runs are then matched in
    order (GitHub starts runs in slot order), which keeps every run at or after its slot
    and stops a run later than the next slot from being shown against the wrong one."""
    paired: dict[datetime, datetime] = {}
    for run in sorted(run_times):
        free = [s for s in slot_times if s <= run and s not in paired]
        if free:
            paired[max(free)] = run
    return dict(zip(sorted(paired), sorted(paired.values())))


def summarise(name: str, crons: list[str], runs: list[dict], start: datetime, end: datetime,
              event: str = "schedule") -> str:
    """Plain-text report for one workflow. `runs` are `gh run list --json` rows; `event`
    is what starts its timed runs: "schedule" (GitHub) or "workflow_dispatch" (a timer)."""
    label, others = ("scheduled", "manual or push runs") if event == "schedule" else ("timer", "other runs")
    scheduled = slots(crons, start, end)
    in_window = sorted((r for r in runs if start <= _time(r["createdAt"]) < end),
                       key=lambda r: r["createdAt"])
    other = [r for r in in_window if r["event"] != event]
    timed = [_time(r["createdAt"]) for r in runs
             if r["event"] == event and start - LOOKBACK <= _time(r["createdAt"]) < end]
    paired = pair_runs(slots(crons, start - LOOKBACK, end), timed)
    fired = [s for s in scheduled if s in paired]
    results: dict[str, int] = {}
    for run in in_window:
        result = run.get("conclusion") or run.get("status") or "unknown"
        results[result] = results.get(result, 0) + 1

    share = f" ({len(fired) / len(scheduled):.0%})" if scheduled else ""
    lines = [
        name,
        f"  {label} slots: {len(scheduled)} | {label} runs fired: {len(fired)}{share}"
        f" | {others}: {len(other)}",
        "  results: " + (", ".join(f"{n} {k}" for k, n in sorted(results.items())) or "no runs"),
    ]
    # Longest stretch with no run at all (what a data series would show as a gap).
    marks = [start] + [_time(r["createdAt"]) for r in in_window] + [end]
    gap, gap_from, gap_to = max(((b - a), a, b) for a, b in zip(marks, marks[1:]))
    lines.append(f"  longest gap without a run: {_duration(gap)}"
                 f" ({gap_from:%d %b %H:%M} to {gap_to:%d %b %H:%M})")
    # A slot with no run before the last timed run was skipped; one after it may still
    # come, since runs can start hours late.
    def listed(times):
        return f" ({', '.join(f'{s:%a %H:%M}' for s in times)})" if 0 < len(times) <= 6 else ""

    last_run = max(paired.values(), default=None)
    unpaired = [s for s in scheduled if s not in paired]
    skipped = [s for s in unpaired if last_run is not None and s < last_run]
    since = [s for s in unpaired if s not in skipped]
    lines.append(f"  slots skipped (no {label} run): {len(skipped)}{listed(skipped)}")
    lines.append(f"  slots with no {label} run since: {len(since)}{listed(since)}")
    # Lateness only means something when slots are hours apart.
    spacing = min((b - a for a, b in zip(scheduled, scheduled[1:])), default=timedelta(days=1))
    if fired and spacing >= timedelta(hours=2):
        late = [f"{paired[s]:%a %H:%M} (+{_duration(paired[s] - s)} after the {s:%H:%M} slot)"
                for s in fired]
        lines.append(f"  {label} runs started: " + "; ".join(late))
    return "\n".join(lines)


def fetch_runs(workflow: str) -> list[dict]:
    output = subprocess.run(
        ["gh", "run", "list", "--workflow", workflow, "--limit", "500",
         "--json", "event,status,conclusion,createdAt"],
        cwd=ROOT, check=True, capture_output=True, text=True,
    ).stdout
    return json.loads(output)


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--hours", type=float, default=24)
    args = parser.parse_args(argv)
    end = datetime.now(timezone.utc)
    start = end - timedelta(hours=args.hours)
    print(f"Last {args.hours:g} hours ({start:%d %b %H:%M} to {end:%d %b %H:%M} UTC)\n")
    for workflow, (name, event, timer_crons) in WORKFLOWS.items():
        crons = timer_crons or workflow_crons(ROOT / ".github" / "workflows" / workflow)
        try:
            runs = fetch_runs(workflow)
        except (OSError, subprocess.CalledProcessError) as error:
            sys.exit(f"Could not list runs with the GitHub CLI (gh): {error}")
        print(summarise(name, crons, runs, start, end, event) + "\n")


if __name__ == "__main__":
    main()
