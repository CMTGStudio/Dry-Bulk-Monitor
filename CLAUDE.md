# Dry Cargo Ledger

Weekly dry bulk market intel, published as a static website and a LinkedIn note from the Dry Cargo Ledger company page. Built by Adam Gormley as a portfolio project for London shipbroking roles (dry bulk). Tagline: "Dry bulk shipping, on the record."

- Live site: https://drycargoledger.vercel.app (custom domain drycargoledger.com planned)
- Repo: https://github.com/CMTGStudio/Dry-Bulk-Monitor (public)
- Framing: broker, not researcher. Lead with the freight call. Use desk language (tonnage, prompt, ballasters, 5TC). Rates every week.

## How it runs

- `build_site.py` pulls IMF PortWatch data and writes `site/index.html`, `site/data.json` and `site/og.png` (helpers in `content.py`, `site_data.py`; styling in `dbm_style.py`; tests in `tests/`).
- `.github/workflows/build-site.yml` runs the build three times a day (06:17, 14:07, 18:17 UTC), plus 15:23, 17:23, 19:23 and 21:23 UTC on Tuesdays as a safety net for the new PortWatch week, and on pushes to main that touch `market_view.json`, a root `*.py` file or `requirements.txt`, then commits `site/` as github-actions[bot] if it changed. Python 3.14.
- Vercel (Hobby, preset "Other", root directory `site`) deploys every push to main.
- `.github/workflows/tonnage-watch.yml` runs `tonnage_watch.py` every 30 minutes (needs the `AIS_TOKEN` repo secret; without it the job skips with a warning). It listens to Open Waters AIS on the Panama approaches for 10 minutes and commits a snapshot of counts and timestamps to the public `tonnage-data` branch, never to main. The ships file (names, types, dimensions by MMSI) is ship-level data, so it lives only in the GitHub Actions cache (lost if unused for 7 days; it then refills) and is never committed. Nothing from it is on the site yet.
- GitHub's scheduled runs are best effort: in Dec 2026 they started hours late or were skipped. `python schedule_check.py` (needs `gh`) compares runs that fired in the last 24 hours with the slots scheduled, for both workflows.
- `market_view.json` is hand-edited weekly: `week_of`, three `view` lines, and `rates` (label, value, unit, change_pct; `null` hides the w/w line).
- `SITE_URL` in build_site.py feeds the full og:image and og:url links. Update it, and `CONTACT_URL` in ais_stream.py (the AIS User-Agent), when the custom domain goes live.

Run locally: `python build_site.py`, then open `site/index.html` in a browser.

## Data: IMF PortWatch (ArcGIS REST, public, no key)

Base: `https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/`
- `Daily_Ports_Data` (portid, date, export_dry_bulk, import_dry_bulk, portcalls_dry_bulk, ISO3)
- `Daily_Chokepoints_Data` (portid, date, n_dry_bulk)
- Max 1,000 rows per request: paginate with resultOffset + resultRecordCount=1000, orderByFields=ObjectId. Server-side sums via outStatistics work.
- Rate limit: a per-minute request-unit quota shared by every PortWatch user. When it is exceeded PortWatch answers "Too many requests" (code 429, often inside a normal 200 response) with "Retry after N sec". `data.portwatch_query` waits as told and retries, up to 5 attempts, then fails with a clear message; the live site keeps its last build. On 14 Dec 2026 the quota stayed exceeded for hours.

Port and route IDs:
- Pilbara: port955 Port Hedland, port276 Dampier, port981 Port Walcott
- Brazil: port1328 Tubarao, port506 Itaqui (appears to include Ponta da Madeira), port2045 Itaguai
- Coking coal: port458 Hay Point
- Guinea: port536 Kamsar, port258 Conakry (PortWatch misses Simandou/Morebaya anchorage loadings entirely)
- China imports: ISO3 = 'CHN'
- Routes: chokepoint1 Suez, chokepoint2 Panama, chokepoint7 Cape of Good Hope (chokepoint21 Magellan possible later)

Method (do not change without asking):
- Trailing windows anchored on each series' latest date. Headline = last 28 days / 4 (weekly rate). "Last 7 days" vs previous 7 days. Year earlier = same window shifted back 364 days.
- Partial-day check (drop the latest day if under 50% of the prior 14-day median) applies to port tonnage only, never to route counts.
- PortWatch publishes weekly on Tuesdays. Port data ends ~4 days before release, routes ~2 days.

Caveats to keep on the site and in notes:
- PortWatch figures are estimates. They understated Port Hedland by ~13% vs official (Oct 2026) and overstated China's fall (~-9% vs customs ~-5%). Trust direction more than exact size.
- Route counts are dry bulk carriers only, all sizes, laden and in ballast. Say "bulkers", never "ships" or "Capesizes". Capesizes cannot transit Panama.

## Rules

- Verify any number before it goes in a note or on the site: recompute it straight from the PortWatch API and compare.
- Git: always `git pull --no-rebase -X ours origin main` before pushing, because the bot commits `site/` three times a day. `site/` is generated, so conflicts there are resolved by rebuilding. Never force push, never `git reset --hard`.
- Secrets: the Open Waters AIS token lives in `.env` as `AIS_TOKEN` (gitignored). Never write it into code or commit it. The repo is public.
- Writing style for anything published: plain, tight, no em dashes.

## Weekly routine

- Tuesday afternoon: PortWatch lands; the Tuesday runs (15:23 to 21:23 UTC, plus 18:17) pick it up. If none has run by early evening, trigger the workflow manually.
- Tuesday evening: check the numbers, update `market_view.json` with Friday's Baltic rates and a three-line view, build, push. Draft the note.
- Wednesday 7 to 8am: post from the company page, site link in the first comment, reshare from Adam's profile within the hour.

## Next up

1. Tonnage watch (live AIS). Source: Open Waters AIS, `wss://ais.openwaters.io/v0/stream` (aisstream-compatible format), coastal receivers only. Region: Panama (a 60-minute `coverage_test.py` run in Dec 2026 heard nothing off Guinea). Built as `tonnage_watch.py` plus the tonnage-watch workflow (see How it runs). Bulker rule v1: AIS type 70 to 79, length 180 to 240m, beam up to 33m, labelled "bulk carriers (estimated)", classified against the ships file; a ship missing a detail the rule needs counts as unclassified, never guessed. Before anything goes on the site: check Open Waters' display terms (each source has its own; AISHub restricts passing on positions from 1 Jan 2027). Upgrade to a small VPS only if needed.
2. Ballaster tracking (coming soon): with coastal-only AIS, detect low-draught departures from China and Singapore plus broadcast destinations.
3. Daily Baltic rates on the site (licensing: Baltic data is paid; look at free headline sources or EEX).
