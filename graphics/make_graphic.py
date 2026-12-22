"""Export the weekly LinkedIn graphic (1080 x 1350 PNG) from calls.json and
bci_closes.csv, with the site's brand from dbm_style.

    python graphics/make_graphic.py            # the latest call in calls.json
    python graphics/make_graphic.py --call 1   # a given call
    python graphics/make_graphic.py --force    # replace an existing export

Writes graphics/exports/dcl-<year>-w<week>.png and never overwrites an
earlier edition unless --force is given. Needs Google Chrome (or Chromium)
and a network connection for the site's Google Fonts stylesheet. It doesn't
touch site/ or call PortWatch.
"""

import argparse
from html import escape, unescape
import json
import os
from pathlib import Path
import re
import shutil
from string import Template
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import dbm_style as ui  # noqa: E402  (brand colours, fonts, logo, name, tagline)

if __package__:
    from . import graphic_data as gd
else:
    import graphic_data as gd  # noqa: E402

TEMPLATE = HERE / "template.html"
EXPORTS = HERE / "exports"
SITE = "drycargoledger.com"
WIDTH, HEIGHT = 1080, 1350
CHART_W = 936
# The chart takes what the other sections leave: full height for two drivers,
# less for a third driver, a previous-call line or a gap note.
CHART_H, CHART_H_PER_EXTRA_DRIVER, CHART_H_PREVIOUS, CHART_H_NOTE = 318, 44, 40, 26
# Three drivers that each fit on one line give some of that height back.
CHART_H_SHORT_DRIVERS, ONE_LINE_DRIVER = 56, 62
CHROME_CANDIDATES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
)


def export_name(year, week):
    return f"dcl-{year}-w{week:02d}.png"


# --------------------------------------------------------------------------
# Chart: inline SVG, drawn in the site's chart style
# --------------------------------------------------------------------------
def chart_svg(window, call, low, high, height=CHART_H):
    b = ui.BRAND
    horizon = call["horizon_trading_days"]
    left, right, top, bottom = 84, 8, 14, 50
    plot_w, plot_h = CHART_W - left - right, height - top - bottom
    slots = len(window) + horizon
    values = [row.value for row in window if row.value is not None]
    # Room for the called zone: Firmer and Softer zones run off the band, so
    # the axis reaches far enough past the threshold to show them.
    reach = {"Steady": [], "Firmer": [high + (high - low) * .45], "Softer": [low - (high - low) * .45]}
    y_min, y_max, ticks = gd.y_scale(values + [low, high] + reach[call["direction"]])

    def x(i):
        return left + i * plot_w / (slots - 1)

    def y(v):
        return top + (y_max - v) * plot_h / (y_max - y_min)

    parts = [f'<svg width="{CHART_W}" height="{height}" viewBox="0 0 {CHART_W} {height}" '
             f'xmlns="http://www.w3.org/2000/svg" font-family="inherit">']
    for tick in ticks:
        parts.append(f'<line x1="{left}" x2="{CHART_W - right}" y1="{y(tick):.1f}" y2="{y(tick):.1f}" '
                     f'stroke="{b["hairline"]}" stroke-width="1.5"/>')
        parts.append(f'<text x="{left - 14}" y="{y(tick):.1f}" text-anchor="end" dominant-baseline="central" '
                     f'font-size="22" fill="{b["muted"]}">{gd.points(tick)}</text>')

    # Paper under the zone first, so no gridline runs through its label.
    # The call zone over the scoring window: where the BCI must close for the
    # call to be right. Steady is the band; Firmer above it; Softer below it.
    last = len(window) - 1
    zone_top, zone_bottom = {"Steady": (high, low), "Firmer": (y_max, high), "Softer": (low, y_min)}[call["direction"]]
    zx, zw = x(last), x(slots - 1) - x(last)
    parts.append(f'<rect x="{zx:.1f}" y="{y(zone_top):.1f}" width="{zw:.1f}" '
                 f'height="{y(zone_bottom) - y(zone_top):.1f}" fill="{b["paper"]}"/>')
    parts.append(f'<rect x="{zx:.1f}" y="{y(zone_top):.1f}" width="{zw:.1f}" '
                 f'height="{y(zone_bottom) - y(zone_top):.1f}" fill="{b["ink"]}" fill-opacity="0.07"/>')
    for level in {"Steady": (low, high), "Firmer": (high,), "Softer": (low,)}[call["direction"]]:
        parts.append(f'<line x1="{zx:.1f}" x2="{x(slots - 1):.1f}" y1="{y(level):.1f}" y2="{y(level):.1f}" '
                     f'stroke="{b["steel"]}" stroke-width="1.5" stroke-dasharray="5 4"/>')
    label = "Steady range" if call["direction"] == "Steady" else f"{call['direction']} zone"
    parts.append(f'<text x="{x(slots - 1) - 10:.1f}" y="{y(zone_top) + 28:.1f}" text-anchor="end" '
                 f'font-size="20" font-weight="600" fill="{b["ink_2"]}">{label}</text>')

    # The line breaks at any session without a verified close.
    segment = []
    segments = []
    for i, row in enumerate(window):
        if row.value is None:
            segments.append(segment)
            segment = []
        else:
            segment.append((x(i), y(row.value)))
    segments.append(segment)
    for seg in segments:
        if len(seg) > 1:
            path = " ".join(f"{px:.1f},{py:.1f}" for px, py in seg)
            parts.append(f'<polyline points="{path}" fill="none" stroke="{b["ink"]}" stroke-width="3.5" '
                         f'stroke-linejoin="round" stroke-linecap="round"/>')
        elif seg:
            parts.append(f'<circle cx="{seg[0][0]:.1f}" cy="{seg[0][1]:.1f}" r="3.5" fill="{b["ink"]}"/>')

    base = window[-1].value
    parts.append(f'<circle cx="{x(last):.1f}" cy="{y(base):.1f}" r="9" fill="{b["ore"]}" '
                 f'stroke="{b["paper"]}" stroke-width="3"/>')
    parts.append(f'<text x="{x(last) + 18:.1f}" y="{y(base):.1f}" dominant-baseline="central" font-size="26" '
                 f'font-weight="700" fill="{b["ore"]}" stroke="{b["paper"]}" stroke-width="8" '
                 f'stroke-linejoin="round" paint-order="stroke">{gd.points(base)}</text>')

    # Dates: the baseline and every fifth session before it, plus the scoring day.
    axis_y = height - 14
    for i in range(last, -1, -5):
        if i < 1:
            break
        parts.append(f'<line x1="{x(i):.1f}" x2="{x(i):.1f}" y1="{top + plot_h}" y2="{top + plot_h + 7}" '
                     f'stroke="{b["steel"]}" stroke-width="1.5"/>')
        parts.append(f'<text x="{x(i):.1f}" y="{axis_y}" text-anchor="middle" font-size="22" '
                     f'fill="{b["muted"]}">{gd.day_month(window[i].day)}</text>')
    parts.append(f'<line x1="{x(slots - 1):.1f}" x2="{x(slots - 1):.1f}" y1="{top + plot_h}" '
                 f'y2="{top + plot_h + 7}" stroke="{b["steel"]}" stroke-width="1.5"/>')
    parts.append(f'<text x="{x(slots - 1):.1f}" y="{axis_y}" text-anchor="end" font-size="22" font-weight="600" '
                 f'fill="{b["ink_2"]}">{gd.day_month(call["scored_on"])}</text>')
    parts.append("</svg>")
    return "".join(parts)


# --------------------------------------------------------------------------
# Page
# --------------------------------------------------------------------------
def previous_html(previous):
    if previous is None:
        return ""
    call = previous["call"]
    said = call["direction"] + (f", {call['bias']} bias" if call["bias"] else "")
    short = call["benchmark_short"]
    week = call["published"].isocalendar()[1]
    text = f"Last call (Week {week}): {escape(said)}. "
    status = previous["status"]
    if status == "pending":
        text += f"Scored on the {gd.day_month(call['scored_on'])} {escape(short)} close: result pending."
    elif status == "unscorable":
        text += f"<b>Unscorable</b>: {escape(previous['reason'])}"
    else:
        outcome = call["outcome"]
        move = f"{previous['move_pct']:+.1f}%".replace("-", "\u2212")
        text += (f"{escape(short)} {gd.points(call['baseline']['value'])} to {gd.points(outcome['value'])}, "
                 f"{move}. <b>{status.capitalize()}.</b>")
    return f'<div class="prev">{text}</div>'


def build_html(data):
    b = ui.BRAND
    call = data["call"]
    base = call["baseline"]
    low, high = data["steady_low"], data["steady_high"]
    band = f"{call['neutral_band_pct']:g}"
    headline = call["direction"] + (f", {call['bias']} bias." if call["bias"] else ".")
    window = data["window"]
    gaps = [row.day for row in window if row.value is None]
    note = ""
    if gaps:
        days = ", ".join(gd.day_month(day) for day in gaps)
        note = f'<div class="chart-note">No verified close for {days}, so the line breaks there.</div>'
    range_value, range_label = {
        "Steady": (f"{gd.points(low)}–{gd.points(high)}", "Steady range"),
        "Firmer": (f"Above {gd.points(high)}", "Firmer if"),
        "Softer": (f"Below {gd.points(low)}", "Softer if"),
    }[call["direction"]]
    drivers = "".join(
        f'<div class="drv"><div class="drv-l">{escape(d["label"])}</div>'
        f'<div class="drv-t">{escape(d["text"])}</div></div>'
        for d in call["drivers"]
    )
    longest = max(len(d["text"]) for d in call["drivers"])
    chart_height = (CHART_H - CHART_H_PER_EXTRA_DRIVER * max(0, len(call["drivers"]) - 2)
                    - (CHART_H_PREVIOUS if data["previous"] else 0) - (CHART_H_NOTE if gaps else 0)
                    + (CHART_H_SHORT_DRIVERS if len(call["drivers"]) == 3 and longest <= ONE_LINE_DRIVER else 0))
    fields = {
        "title": f"{b['name']}, Week {data['week']} {data['year']}",
        "fonts_url": ui._FONTS_URL,
        "font": b["font_display"],
        "ink": b["ink"], "ink_2": b["ink_2"], "muted": b["muted"], "steel": b["steel"],
        "ore": b["ore"], "paper": b["paper"], "hairline": b["hairline"], "wash": b["wash"],
        "logo": ui.ICON.read_text(encoding="utf-8"),
        "brand": escape(b["name"]),
        "tagline": escape(b["tagline"]),
        "week": data["week"],
        "year": data["year"],
        "kicker": escape(f"{call['vessel_class']} outlook"),
        "headline": escape(headline),
        "head_size": "128px" if len(headline) <= 16 else "116px",
        "conviction": escape(f"{call['conviction'].capitalize()} conviction"),
        "window": escape(gd.date_range(base["date"], call["scored_on"])),
        "bench_label": escape(call["benchmark"]),
        "bench_value": gd.points(base["value"]),
        "bench_sub": f"pts, close {gd.day_month(base['date'])}",
        "range_label": range_label,
        "range_value": range_value,
        "range_sub": f"±{band}% of {gd.points(base['value'])}",
        "assess_value": gd.day_month(call["scored_on"]),
        "assess_sub": f"{escape(call['benchmark_short'])} close",
        "chart_label": escape(f"{call['benchmark_short']} daily close, last {len(window)} sessions"),
        "chart": chart_svg(window, call, low, high, chart_height),
        "chart_note": note,
        "drivers": drivers,
        "driver_size": "31px" if longest <= 60 and len(call["drivers"]) < 3 else "27px",
        "previous": previous_html(data["previous"]),
        "site": SITE,
        "source": escape(f"Source: {data['closes_source']}."),
    }
    return Template(TEMPLATE.read_text(encoding="utf-8")).substitute(fields)


# --------------------------------------------------------------------------
# Export
# --------------------------------------------------------------------------
def find_chrome():
    configured = os.environ.get("CHROME")
    for candidate in ([configured] if configured else []) + list(CHROME_CANDIDATES):
        path = candidate if os.path.isabs(candidate) else shutil.which(candidate)
        if path and os.path.exists(path):
            return path
    raise SystemExit("Google Chrome or Chromium is needed. Install it, or set CHROME=/path/to/chrome.")


def _chrome(chrome, profile, *args):
    command = [chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
               "--no-default-browser-check", f"--user-data-dir={profile}",
               "--force-device-scale-factor=1", f"--window-size={WIDTH},{HEIGHT}",
               "--virtual-time-budget=15000", *args]
    return subprocess.run(command, capture_output=True, text=True, timeout=120)


def render(html, destination):
    """Render with headless Chrome, check fonts and fit, then screenshot."""
    from PIL import Image

    chrome = find_chrome()
    with tempfile.TemporaryDirectory() as work:
        page = Path(work) / "edition.html"
        page.write_text(html, encoding="utf-8")
        profile = Path(work) / "profile"
        dom = _chrome(chrome, profile, "--dump-dom", page.as_uri())
        match = re.search(r'data-check="([^"]*)"', dom.stdout)
        if not match:
            raise SystemExit("Chrome didn't finish laying out the page.\n" + dom.stderr[-2000:])
        check = json.loads(unescape(match.group(1)))
        if not check["faces"]:
            raise SystemExit("The Libre Franklin web font didn't load (offline?). Nothing was exported.")
        if check["issues"]:
            raise SystemExit("Layout problems, nothing exported:\n- " + "\n- ".join(check["issues"]))
        shot = Path(work) / "shot.png"
        _chrome(chrome, profile, f"--screenshot={shot}", page.as_uri())
        if not shot.exists():
            raise SystemExit("Chrome didn't write the screenshot.")
        with Image.open(shot) as image:
            if image.size != (WIDTH, HEIGHT):
                raise SystemExit(f"Screenshot is {image.size[0]} x {image.size[1]}, not {WIDTH} x {HEIGHT}.")
            image.convert("RGB").save(destination, "PNG", optimize=True)
    return check


def main(argv=None):
    parser = argparse.ArgumentParser(description="Export the weekly Dry Cargo Ledger LinkedIn graphic.")
    parser.add_argument("--call", type=int, help="call id in calls.json (default: the latest)")
    parser.add_argument("--force", action="store_true", help="replace an existing export of that edition")
    parser.add_argument("--html", type=Path, help="also save the rendered HTML here, for checking")
    args = parser.parse_args(argv)

    data = gd.edition(args.call)
    if data["warning"]:
        print("Note:", data["warning"])
    EXPORTS.mkdir(exist_ok=True)
    destination = EXPORTS / export_name(data["year"], data["week"])
    if destination.exists() and not args.force:
        raise SystemExit(f"{destination.relative_to(HERE.parent)} already exists. "
                         "Earlier editions are kept; pass --force to replace this one.")
    html = build_html(data)
    if args.html:
        args.html.write_text(html, encoding="utf-8")
    check = render(html, destination)
    print(f"Wrote {destination.relative_to(HERE.parent)} ({WIDTH} x {HEIGHT}, headline {check['headline_px']:g}px)")


if __name__ == "__main__":
    main()
