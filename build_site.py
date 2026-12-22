"""Build the static Dry Cargo Ledger: python build_site.py.

Optionally pass --site-url with the eventual public URL to make social-preview
image/canonical URLs absolute. No Streamlit server is used by this builder.
"""

import argparse
from datetime import datetime, timezone
from html import escape
import json
import os
from pathlib import Path
import shutil
import tempfile
from urllib.parse import urljoin, urlparse

from PIL import Image
import requests

import dbm_style as ui
from charts import trailing_comparison_chart
from content import (
    CHAIN, CHINA_CAPTION, COAL_CAPTION, FOOTER, IRON_CAPTION,
    RELEASE_NOTE, ROUTES_CAPTION,
)
from data import PORTS, PortWatchRetriesExhausted
from site_data import (
    CHART_WINDOW_DAYS, YEAR_SHIFT_DAYS, export_snapshot, load_measures,
    measures_from_export, trailing_comparison, trailing_reading,
)
from social_image import render_og
from market_view import load_market_view
import tonnage_site

SITE_URL = "https://drycargoledger.vercel.app"
ROOT = Path(__file__).resolve().parent
STATIC_METHOD = (
    "Weekly rates are the last 28 days' total divided by four, up to the latest complete "
    "day in each series. Year on year compares the same 28 days shifted back 364 days, so "
    "weekdays line up. The last 7 days are compared with the 7 days before, which moves "
    "around more."
)
FAVICONS = tuple(
    ROOT / "assets" / "brand" / "favicons" / f"dcl-favicon-{size}.png"
    for size in (16, 32, 180, 512)
)
FAVICON_ICO = "favicon.ico"
FAVICON_ICO_SIZES = (16, 32, 48)


def write_favicon_ico(destination):
    """Pack the brand favicon into favicon.ico for tools that only request /favicon.ico.

    The 16 and 32px frames are the brand PNGs as drawn; 48px is scaled from the 512px PNG.
    """
    by_size = {int(path.stem.rsplit("-", 1)[1]): path for path in FAVICONS}
    drawn = [Image.open(by_size[16]), Image.open(by_size[32])]
    try:
        with Image.open(by_size[512]) as base:
            base.save(
                destination, format="ICO",
                sizes=[(size, size) for size in FAVICON_ICO_SIZES],
                append_images=drawn,
            )
    finally:
        for image in drawn:
            image.close()


def last_7_display(item):
    scale = 1_000_000.0 if item.unit == "Mt" else 1.0
    return float(item.weekly.sort_index().iloc[-1]) / scale


def card(item, label=None):
    latest, yoy, wow = trailing_reading(item)
    return ui.card(
        label or item.label, latest, item.unit, yoy=yoy, wow=wow,
        decimals=item.decimals, last_7=last_7_display(item),
    )


def chart(item):
    fig = trailing_comparison_chart(item.average, item.label)
    ui.style_fig(fig, unit=item.unit, decimals=item.decimals)
    fragment = fig.to_html(
        include_plotlyjs="cdn", full_html=False, config=ui.PLOTLY_CONFIG,
        div_id=f"chart-{item.key}", default_width="100%",
    )
    return (
        f'<div class="dbm-chart" aria-label="{escape(item.label)} comparison chart">'
        f'{fragment}</div><div class="dbm-note">Axis does not start at zero.</div>'
    )


def history_note(item):
    if item.average.shift(YEAR_SHIFT_DAYS).tail(CHART_WINDOW_DAYS).isna().any():
        return ui.caption_html(
            "Year-earlier comparisons are shown only where history is available."
        )
    return ""


def short_date(day):
    return f"{day.day} {day:%b %Y}"


def iron_dates(measures):
    """The iron ore section's data date, or both when Pilbara and Brazil end on different days."""
    pilbara, brazil = (measures[key].daily_data_to for key in ("pilbara", "brazil"))
    if pilbara == brazil:
        return f"Data to {short_date(pilbara)}"
    return f"Pilbara to {short_date(pilbara)}, Brazil to {short_date(brazil)}"


def ports_line(ports):
    """Say which ports a series covers: "Exports from A, B and C"."""
    return f"Exports from {', '.join(ports[:-1])} and {ports[-1]}"


def sections_metadata(measures):
    # Choose the finding's subject; unavailable comparisons must not outrank real values.
    route_changes = {key: trailing_reading(measures[key])[1] for key in ["cape", "suez", "panama"]}
    route_key = max(
        route_changes,
        key=lambda key: abs(route_changes[key]) if route_changes[key] is not None else -1,
    )
    route = measures[route_key]
    routes_to = max(measures[k].daily_data_to for k in ("cape", "suez", "panama"))
    specs = [
        ("iron-ore", "Iron ore", "pilbara", "Pilbara iron ore exports",
         f"Million tonnes per week · Rolling 28 days, weekly rate · {iron_dates(measures)}"),
        ("coal", "Steelmaking coal", "hay_point", "Hay Point coal exports",
         f"Hay Point, Queensland, Australia · Rolling 28 days, weekly rate · Data to {short_date(measures['hay_point'].daily_data_to)}"),
        ("china", "China imports", "china", "China's dry bulk imports",
         f"All dry bulk cargoes · Rolling 28 days, weekly rate · Data to {short_date(measures['china'].daily_data_to)}"),
        ("routes", "Shipping routes", route_key, f"{route.label} bulker transits",
         f"Bulker transits per week · Rolling 28 days, weekly rate · Data to {short_date(routes_to)}"),
    ]
    result = []
    for number, (anchor, kicker, key, subject, dek) in enumerate(specs, 1):
        _, yoy, _ = trailing_reading(measures[key])
        result.append({
            "anchor": anchor, "number": number, "kicker": kicker,
            "headline": ui.finding(subject, yoy), "dek": dek,
        })
    return result


def section(metadata):
    return ui.section_html(
        metadata["anchor"], metadata["number"], metadata["kicker"],
        metadata["headline"], metadata["dek"],
    )


def page_body(measures, snapshot, generated_at):
    ports_to = max(measures[k].daily_data_to for k in ("pilbara", "brazil", "hay_point", "china"))
    routes_to = max(measures[k].daily_data_to for k in ("cape", "suez", "panama"))
    parts = [ui.masthead_html(
        ports_to, CHAIN, routes_to=routes_to, show_week=False,
    )]
    parts.append(ui.market_view_html(snapshot.get("market_view")))
    parts.append(ui.glance_html([
        card(measures[entry["key"]], entry["label"]) for entry in snapshot["at_a_glance"]
    ], subtitle="Rolling 28 days, weekly rate"))
    parts.append(ui.caption_html(RELEASE_NOTE))
    parts.append(section(snapshot["sections"][0]))
    iron = []
    for key in ["pilbara", "brazil"]:
        item = measures[key]
        ports = [name for name, region in PORTS.values() if region == item.label]
        iron.append(
            "<div>" + ui.cards_html([card(item)]) + chart(item)
            + ui.caption_html(ports_line(ports)) + history_note(item) + "</div>"
        )
    parts.append('<div class="dbm-grid dbm-two">' + "".join(iron) + "</div>")
    parts.append(ui.caption_html(IRON_CAPTION))
    for index, key, caption in [
        (1, "hay_point", COAL_CAPTION), (2, "china", CHINA_CAPTION),
    ]:
        item = measures[key]
        parts.extend([
            section(snapshot["sections"][index]),
            '<div class="dbm-grid dbm-split"><div>' + ui.cards_html([card(item)])
            + "</div><div>" + chart(item) + "</div></div>",
            ui.caption_html(caption), history_note(item),
        ])
    parts.append(section(snapshot["sections"][3]))
    parts.append('<div class="dbm-grid dbm-three">' + "".join(
        "<div>" + ui.cards_html([card(measures[key])]) + chart(measures[key])
        + history_note(measures[key]) + "</div>" for key in ["cape", "suez", "panama"]
    ) + "</div>")
    parts.append(ui.caption_html(ROUTES_CAPTION))
    tonnage = snapshot.get("tonnage_watch")
    parts.append(ui.section_html(
        "tonnage-watch", 5, "Tonnage watch",
        tonnage_site.headline(tonnage), tonnage_site.dek(tonnage),
    ))
    parts.append('<div class="dbm-tonnage">' + tonnage_site.body_html(tonnage, generated_at) + "</div>")
    parts.append(tonnage_site.credit_html())
    parts.append(
        '<details class="dbm-sources"><summary>Sources and method</summary>'
        f"<p>{escape(FOOTER)}</p><p>{escape(STATIC_METHOD)}</p></details>"
    )
    parts.append(ui.footer_html(f"{short_date(generated_at)} at {generated_at:%H:%M} UTC"))
    return "\n".join(parts)


def render_page(measures, snapshot, generated_at, site_url=None):
    site_url = (site_url or SITE_URL).rstrip("/") + "/"
    image_url = urljoin(site_url, "og.png")
    title = escape(ui.BRAND["name"], quote=True)
    description = escape(
        f'{ui.BRAND["tagline"]} {ui.BRAND["standfirst"]}',
        quote=True,
    )
    canonical = (
        f'<link rel="canonical" href="{escape(site_url, quote=True)}">\n'
        f'<meta property="og:url" content="{escape(site_url, quote=True)}">'
    ) if site_url else ""
    layout = (ROOT / "static_layout.css").read_text()
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{description}">
<meta property="og:type" content="website">
<meta property="og:title" content="{title}">
<meta property="og:site_name" content="{title}">
<meta property="og:description" content="{description}">
<meta property="og:image" content="{escape(image_url, quote=True)}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:type" content="image/png">
<meta property="og:image:alt" content="Dry Cargo Ledger: Pilbara iron ore exports, this year and a year earlier">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{title}">
<meta name="twitter:description" content="{description}">
<meta name="twitter:image" content="{escape(image_url, quote=True)}">
<meta name="twitter:image:alt" content="Pilbara iron ore exports, rolling 28 days, weekly rate">
<link rel="icon" type="image/x-icon" sizes="16x16 32x32 48x48" href="{FAVICON_ICO}">
<link rel="icon" type="image/png" sizes="16x16" href="dcl-favicon-16.png">
<link rel="icon" type="image/png" sizes="32x32" href="dcl-favicon-32.png">
<link rel="apple-touch-icon" sizes="180x180" href="dcl-favicon-180.png">
<link rel="icon" type="image/png" sizes="512x512" href="dcl-favicon-512.png">
<link rel="alternate" type="application/json" title="Dry Cargo Ledger data" href="data.json">
{canonical}
{ui.stylesheet()}
<style>{layout}</style>
</head>
<body>
<main class="block-container dbm-static">
{page_body(measures, snapshot, generated_at)}
</main>
</body>
</html>
"""


def print_series_summary(measures):
    """Print latest date, 28-day weekly rate, year-earlier figure, YoY % and last-7-days value."""
    for item in measures.values():
        comparison = trailing_comparison(item.average)
        latest_rate, yoy, _ = trailing_reading(item)
        earlier_rate = comparison["earlier"].iloc[-1]
        last_7_val = last_7_display(item)
        fmt = f"{{:,.{item.decimals}f}}"
        rate_str = f"{fmt.format(latest_rate)} {item.unit}"
        earlier_str = "n/a" if earlier_rate != earlier_rate else f"{fmt.format(earlier_rate)} {item.unit}"
        yoy_str = "n/a" if yoy is None else f"{yoy:+.1f}%"
        last_7_str = f"{fmt.format(last_7_val)} {item.unit}"
        print(
            f"[Dry Cargo Ledger] {item.label} | date={item.daily_data_to:%Y-%m-%d} | "
            f"28d weekly rate={rate_str} | year earlier={earlier_str} | "
            f"YoY={yoy_str} | last 7d={last_7_str}",
            flush=True,
        )


# PortWatch errors that mean "unavailable for now", once data.portwatch_query has done
# its retries. The build then falls back to the last published PortWatch data, so the
# rest of the page (the Tonnage watch snapshot) still refreshes. Anything else, such as
# PortWatch data that fails a check (ValueError), still fails the build.
PORTWATCH_UNAVAILABLE = (PortWatchRetriesExhausted, requests.RequestException)


def warn(title: str, message: str) -> None:
    """Print a warning; on GitHub Actions also as an annotation on the run's page, and
    set the build step's `portwatch` output to "reused" for the commit message."""
    print(f"Warning: {title}. {message}", flush=True)
    if os.environ.get("GITHUB_ACTIONS") == "true":
        one_line = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        print(f"::warning title={title}::{one_line}", flush=True)
        if os.environ.get("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as outputs:
                outputs.write("portwatch=reused\n")


def portwatch_measures(output, reuse_data=False):
    """The PortWatch series: downloaded, or with --reuse-data (or when PortWatch is
    unavailable and an earlier build exists) read back from OUTPUT/data.json unchanged."""
    previous_path = Path(output) / "data.json"
    if not reuse_data:
        try:
            return load_measures()
        except PORTWATCH_UNAVAILABLE as error:
            if not previous_path.exists():
                raise
            warn(
                "PortWatch unavailable",
                f"{error} Rebuilt with the PortWatch data from the last build, unchanged; "
                "the rest of the page is refreshed. A later run will fetch PortWatch again.",
            )
    previous = json.loads(previous_path.read_text(encoding="utf-8"))
    print("Reusing PortWatch data from the last build (no PortWatch requests).", flush=True)
    return measures_from_export(previous)


def build(output=ROOT / "site", site_url=None, reuse_data=False):
    site_url = site_url or SITE_URL
    if site_url:
        parsed = urlparse(site_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("--site-url must be a complete http(s) public website URL.")
        site_url = site_url.rstrip("/") + "/"
    market_view = load_market_view()
    measures = portwatch_measures(output, reuse_data)
    tonnage = tonnage_site.load_snapshot()
    print_series_summary(measures)
    generated_at = datetime.now(timezone.utc).replace(microsecond=0)
    snapshot = export_snapshot(measures, generated_at)
    snapshot["market_view"] = market_view
    snapshot["sections"] = sections_metadata(measures) + [{
        "anchor": "tonnage-watch", "number": 5, "kicker": "Tonnage watch",
        "headline": tonnage_site.headline(tonnage), "dek": tonnage_site.dek(tonnage),
    }]
    snapshot["tonnage_watch"] = tonnage
    snapshot["context_figures"] = {
        "china_customs_comparison_month": "2026-10",
        "portwatch_china_dry_bulk_year_on_year_pct_approx": -9,
        "customs_iron_ore_year_on_year_pct": -5.1,
        "customs_coal_year_on_year_pct": -5.5,
        "portwatch_volume_understatement_pct_range": [10, 15],
    }
    snapshot["public_site_url"] = site_url
    page = render_page(measures, snapshot, generated_at, site_url)
    encoded = json.dumps(snapshot, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    # Do not replace a working build until downloads, HTML, JSON and image succeed.
    work = ROOT / ".local"
    work.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="static-build-", dir=work) as temporary:
        staging = Path(temporary)
        (staging / "index.html").write_text(page, encoding="utf-8")
        (staging / "data.json").write_text(encoded, encoding="utf-8")
        render_og(measures["pilbara"], staging / "og.png")
        for favicon in FAVICONS:
            shutil.copy2(favicon, staging / favicon.name)
        write_favicon_ico(staging / FAVICON_ICO)
        output = Path(output)
        output.mkdir(parents=True, exist_ok=True)
        for path in staging.iterdir():
            shutil.copy2(path, output / path.name)
        retained_icons = {favicon.name for favicon in FAVICONS} | {FAVICON_ICO}
        for obsolete in output.rglob("*"):
            is_icon = any(word in obsolete.stem.lower() for word in ("favicon", "icon"))
            if (
                obsolete.is_file()
                and obsolete.suffix.lower() in {".png", ".svg", ".ico", ".webp"}
                and is_icon
                and obsolete.relative_to(output).as_posix() not in retained_icons
            ):
                obsolete.unlink()
    print(f"Built {output / 'index.html'}")
    print(f"Saved {output / 'data.json'} and 1200×630 {output / 'og.png'}")
    print(f"Updated {generated_at:%d %b %Y at %H:%M:%S UTC}")
    if not site_url:
        print("Hosting tip: pass --site-url PUBLIC_URL to emit absolute social-preview image URLs.")
    return snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "site")
    parser.add_argument("--site-url", help="Final public base URL, including any subdirectory.")
    parser.add_argument(
        "--reuse-data", action="store_true",
        help="Rebuild from the PortWatch data in OUTPUT/data.json instead of calling PortWatch.",
    )
    args = parser.parse_args()
    build(args.output, args.site_url, reuse_data=args.reuse_data)


if __name__ == "__main__":
    main()
