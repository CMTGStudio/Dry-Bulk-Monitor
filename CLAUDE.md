# Dry Cargo Ledger

Weekly dry bulk market intel, published as a static website and a LinkedIn note from the Dry Cargo Ledger company page. Built by Adam Gormley as a portfolio project for London shipbroking roles (dry bulk). Tagline: "Dry bulk shipping, on the record."

- Live site: https://drycargoledger.vercel.app (custom domain drycargoledger.com planned)
- Repo: https://github.com/CMTGStudio/Dry-Bulk-Monitor (public)
- Framing: broker, not researcher. Lead with the freight call. Use desk language (tonnage, prompt, ballasters, 5TC). Rates every week.

## How it runs

- `build_site.py` pulls IMF PortWatch data and writes `site/index.html`, `site/data.json` and `site/og.png` (helpers in `content.py`, `site_data.py`; styling in `dbm_style.py`; tests in `tests/`).
- `.github/workflows/build-site.yml` runs the build three times a day (06:17, 14:07, 18:17 UTC), plus 15:23, 17:23, 19:23 and 21:23 UTC on Tuesdays as a safety net for the new PortWatch week, and on pushes to main that touch `market_view.json`, a root `*.py` file or `requirements.txt`, then commits `site/` as github-actions[bot] if it changed. Python 3.14.
- Vercel (Hobby, preset "Other", root directory `site`) deploys every push to main.
- `.github/workflows/tonnage-watch.yml` runs `tonnage_watch.py` every hour (needs the `AIS_TOKEN` repo secret; without it the job skips with a warning). It listens to Open Waters AIS on the Panama approaches for 10 minutes and commits a snapshot of counts and timestamps to the public `tonnage-data` branch, never to main. The ships file (names, types, dimensions by MMSI) is ship-level data, so it lives only in the GitHub Actions cache (lost if unused for 7 days; it then refills) and is never committed. The site's Tonnage watch section (`tonnage_site.py`, section 05) shows the latest snapshot's counts and timestamps, read at build time with `git fetch` of `tonnage-data`, with the Open Waters credit line directly under it.
- Tonnage watch timer: it has no GitHub schedule (GitHub fired only 2 of 54 of its 30-minute slots on 15 to 16 Dec 2026). cron-job.org (Adam's account) calls the workflow_dispatch API every hour at minute 11, Europe/London: POST `https://api.github.com/repos/CMTGStudio/Dry-Bulk-Monitor/actions/workflows/tonnage-watch.yml/dispatches`, body `{"ref":"main"}`, headers `Authorization: Bearer <token>`, `Accept: application/vnd.github+json`, `X-GitHub-Api-Version: 2022-11-28`, `Content-Type: application/json`. Success is 204. The token is a fine-grained PAT, this repo only, Actions read/write, 90-day expiry (made 16 to 17 Dec 2026, so due about mid-March 2027; the exact date is on its token page): it lives only in cron-job.org, never in the repo. A 401 means it expired; regenerate it at github.com/settings/personal-access-tokens and update the header. cron-job.org emails on failures and disables a job after 25 failures in a row. The URL must start with https:// (http gets a 301 that cron-job.org does not follow).
- GitHub's scheduled runs are best effort: in Dec 2026 they started hours late or were skipped. `python schedule_check.py` (needs `gh`) pairs the runs of the last 24 hours with the slots due and names any slot that was skipped: GitHub's schedule for the site build, the cron-job.org hourly slots (workflow_dispatch runs) for Tonnage watch.
- `market_view.json` is hand-edited weekly: `week_of`, three `view` lines, `rates` (label, value, unit, change_pct; `null` hides the w/w line) and `rates_source` (the line under the rates: observation date and source).
- `SITE_URL` in build_site.py feeds the full og:image and og:url links. Update it, and `CONTACT_URL` in ais_stream.py (the AIS User-Agent), when the custom domain goes live.
- LinkedIn graphic (local only, not deployed): `python graphics/make_graphic.py` renders the latest call in `calls.json` with headless Chrome into `graphics/exports/dcl-<year>-w<week>.png`, never overwriting an earlier edition. Inputs: `calls.json` (append-only call ledger: call, baseline, scoring date, drivers, outcome) and `bci_closes.csv` (verified BCI closes, each with its dated Trading Economics story; a blank close is never filled in). Weekly steps in `graphics/README.md`. If `SITE` in make_graphic.py should show the custom domain, change it there too.

Run locally: `python build_site.py`, then open `site/index.html` in a browser.

## Data: IMF PortWatch (ArcGIS REST, public, no key)

Base: `https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/`
- `Daily_Ports_Data` (portid, date, export_dry_bulk, import_dry_bulk, portcalls_dry_bulk, ISO3)
- `Daily_Chokepoints_Data` (portid, date, n_dry_bulk)
- Max 1,000 rows per request: paginate with resultOffset + resultRecordCount=1000, orderByFields=ObjectId. Server-side sums via outStatistics work.
- Rate limit: a per-minute request-unit quota shared by every PortWatch user. When it is exceeded PortWatch answers "Too many requests" (code 429, often inside a normal 200 response) with "Retry after N sec". `data.portwatch_query` waits as told and retries, up to 5 attempts per request, then gives up. On Tuesdays (UTC), the release day, a build instead keeps retrying for up to 15 minutes of waiting in all, shared by its requests (`data.TUESDAY_WAIT_BUDGET`; the build job's timeout is 25 minutes to fit it). The build then falls back to the PortWatch data in `site/data.json`, unchanged, so the rest of the page (Tonnage watch) still refreshes: it warns on the run's page and the bot's commit reads "Site rebuild ... (PortWatch unavailable, data reused)". The same happens on a 499 or a connection error; PortWatch data that fails a check still fails the build. On 14 Dec 2026 the quota stayed exceeded for hours. The quota is for the whole service, not per caller: on 21 Dec 2026 a 2-unit query from a home connection was refused with no build of ours running, at 8,000 to 10,000 units a minute against limits of 6,000 (page queries) and 10,000 (count queries). Our queries cost about 2 to 3 units each (the `x-esri-query-request-units` header), so the build is a tiny share of the load.
- Weekly refresh: while PortWatch rewrites a layer (Tuesdays), it can briefly answer 499 "Token Required" (15 Dec 2026, chokepoints layer). The layers are still public and need no token; `portwatch_query` retries a 499 with the same waits and logs the cause of each retry ("PortWatch error 499 ..." or "PortWatch error 429 ...").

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
- On the page, one general line: PortWatch figures are modelled estimates from ship tracking; read them for direction and timing more than exact size. No accuracy percentages on the page.
- On the methodology page only, as dated single comparisons with their figures: Port Hedland, Oct 2026, PortWatch about 13% below the official figure; China, Oct 2026, PortWatch dry bulk imports about -9% year on year vs China customs iron ore -5.1% and coal -5.5%. Do not generalise them into a standing error range.
- Route counts are dry bulk carriers only, all sizes, laden and in ballast. Say "bulkers", never "ships" or "Capesizes". Capesizes can't transit Panama fully laden.

## Rules

- Verify any number before it goes in a note or on the site: recompute it straight from the PortWatch API and compare.
- Git: always `git pull --no-rebase -X ours origin main` before pushing, because the bot commits `site/` three times a day. `site/` is generated, so conflicts there are resolved by rebuilding. Never force push, never `git reset --hard`.
- Secrets: the Open Waters AIS token lives in `.env` as `AIS_TOKEN` (gitignored). Never write it into code or commit it. The repo is public.
- Writing style for anything published: plain, tight, no em dashes. It must read as written by a broker, not generated: no scene-setting fragments ("Where the voyages end."), no "X, not Y" closers, no general lessons ("tends to support rates"), nothing said twice. A caption says what the series covers and at most one useful fact.

## Weekly routine

- Tuesday afternoon: PortWatch lands; the Tuesday runs (15:23 to 21:23 UTC, plus 18:17) pick it up. If none has run by early evening, trigger the workflow manually. A run that fell back (commit "... (PortWatch unavailable, data reused)", masthead dates unchanged) has not picked up the new week: wait for the next Tuesday run or trigger one. If the GitHub builds keep failing to reach PortWatch, run `python build_site.py` locally and push `site/` instead (pull first as usual). If PortWatch refuses locally too, `python build_site.py --reuse-data` rebuilds from the PortWatch data already in `site/data.json`, unchanged, with no PortWatch calls.
- Tuesday evening: check the numbers, update `market_view.json` with Friday's Baltic rates and a three-line view, build, push. Draft the note. Add the week's BCI closes to `bci_closes.csv`, score last week's call and append this week's in `calls.json`, then `python graphics/make_graphic.py` for the note's graphic.
- Wednesday 7 to 8am: post from the company page, site link in the first comment, reshare from Adam's profile within the hour.

## Roadmap (revised short-term direction, Dec 2026)

Dry Cargo Ledger is a broker-oriented dry bulk market intelligence site that uses physical shipping fundamentals to form informed, accountable commercial views on freight markets. It is not a generic research dashboard and does not try to replicate commercial shipping intelligence platforms.

What sets it apart:
- Commercial freight views supported by physical shipping data.
- Transparent, historically contextualised trade flow indicators.
- Tonnage and chokepoint monitoring.
- An accountable historical record of published market calls.

Keep the existing design identity and everything that works. Work through the priorities in order.

**Next session (Fri 18 Dec 2026), first: a mobile readability pass**, before Priority 2. Most visitors arrive from LinkedIn on an iPhone. Checked at 393px wide on 17 Dec 2026: no sideways overflow and charts don't trap scrolling, but the page runs about 9 screens and the first screen shows no data. Aim for about 5 screens, same design identity, desktop just leaner. Layout and wording only, no PortWatch calls needed (use `--reuse-data`):
- First screen shows the call: tighter masthead, one-line intro, the section menu as one swipeable row, then the market view with the BDI/BCI and one line stating the current call (direction, bias, scoring date) above the fold.
- Glance cards: big number plus the year-on-year line; the last-7-days line small and grey, or desktop only (it wraps over three lines in half-width cards).
- Sections: drop the stat card that repeats the glance number; a labelled line above each chart naming the ports ("Exports from Port Hedland, Dampier and Port Walcott", "Tubarao, Itaqui and Itaguai (Brazil)"); shorter charts (about 240px on mobile); captions cut to one or two sentences. "Axis does not start at zero" and "Rolling 28 days, weekly rate" said once, in plain words, near the top.
- Shipping routes: Panama full size; Cape of Good Hope and Suez compact.
- Tonnage watch: one headline number with the Pacific and Atlantic split; zone table and definitions in a collapsed "How this is counted" box. (The plain subtitle was done 22 Dec 2026. Don't write "updated hourly": the page only picks up a snapshot when it rebuilds.) Later: a vs 7-day average line from the tonnage-data history.
- Plain masthead dates ("Port data to 11 Dec, route data to 13 Dec").
- Load Plotly once: `build_site.py` embeds it with `include_plotlyjs="cdn"` on every chart, so the page loads it 7 times.
- Check the result at iPhone width in the browser before pushing.

**Then: Priority 2, with the Priority 1 fixes alongside it** so the page can be rebuilt and checked from the cache. Priority 1's audit was done on 14 Dec 2026 (findings and decisions below). For Priority 2: cache history in the repo and fetch only recent weeks, using server-side daily totals (`outStatistics` with `groupByFieldsForStatistics`) to cut the request count.

### Priority 1: Strengthen the foundations
- Audit and correct existing calculations, terminology and methodology.
- Clarify commodity proxy definitions and data source attribution.
- Add a dedicated methodology page.
- Separate data observation dates from website refresh timestamps.
- Remove unsupported causal claims and estimation accuracy statements.
- Preserve Tonnage Watch and all working functionality.
- Tonnage Watch: Open Waters' terms confirmed 14 Dec 2026, and the section is on the site (counts and timestamps only).

Audit findings (14 Dec 2026, from the code and the live page). Fixed 21 to 22 Dec 2026: the headlines, and the page copy (unsupported claims and the 10-15% range removed, port series described as all dry bulk, both iron ore dates shown when they differ, the footer time labelled "Page refreshed"). Still open: `context_figures` in data.json, the data.json date names, the masthead showing the latest port date only, and the methodology page. The numbers were not recomputed from the API because PortWatch was rate-limited; do that once the Priority 2 cache exists, which also lets the page be rebuilt and checked without calling PortWatch.
- Dates:
  - Iron ore section says "Data to 04 December" (max of Pilbara and Brazil), but Brazil ends 3 Dec. Show each series' own date.
  - Masthead "Ports to 4 Dec" is the latest of the port series; Hay Point and Brazil end 3 Dec.
  - Footer "Updated <time>" is the page build time, not a data date; it reads as if the data changed. Label it as a page refresh, next to the data dates.
  - data.json: `week_ending`, `complete_week_to` and `dates.ports_week_ending` hold daily anchor dates (leftovers from the old weekly method). `updated_at_utc` is the build time.
- Headlines (fixed 21 Dec 2026: every headline now states the 28-day year-on-year move; the last-7-days move stays on the cards): `dbm_style.finding` switched to the 7-day vs previous 7-day move when it exceeds 10% ("down 14% on last week"). That puts the noisiest number in the headline (Panama is about 21 vs 26 transits). The routes section also picks its subject by the biggest year-on-year move, then reports the 7-day move.
- Terminology:
  - "on last week" / "vs last week" means the last 7 days vs the 7 before; say so.
  - "24 bulkers" for Panama is transits per week (28-day total / 4), not distinct ships.
  - "Steelmaking coal" for Hay Point is all dry bulk exports there (mostly met coal).
- Proxy definitions: every port series is PortWatch's modelled `export_dry_bulk` (or `import_dry_bulk`) for those ports, all dry bulk cargoes, not one commodity:
  - Pilbara: mostly iron ore.
  - Brazil: likely includes grain at Itaqui and Tubarao (seasonal), not confirmed.
  - China: all dry bulk imports.
  - Define each proxy and its source on the page.
- Unsupported claims or accuracy statements on the page:
  - FOOTER "run roughly 10-15% below official port figures" is generalised from one Port Hedland check.
  - CHINA_CAPTION's customs comparison, and "arrivals lagging exports usually mean more ships at sea or waiting".
  - COAL_CAPTION "points to healthier demand across sizes".
  - ROUTES_CAPTION "fewer Panama transits push cargoes onto longer routes ... tends to support rates", which the market view itself contradicts ("some has dropped away").
  - data.json `context_figures` (customs comparison and the 10-15% range).
  - IRON_CAPTION's tonne-mile point (Brazil about 3x Pilbara's distance to China) is sound but should cite documented distances (Priority 4).
- Rates box: "Baltic Exchange, as publicly reported, Friday close" has no exact observation date. C3 is outside the Priority 5 set (BDI and Capesize 182 5TC).
- Leftover code: `content.IRON_DEK` is unused. `data.weekly_comparison` (used by charts.py) and `data.reading` (tests only) belong to the old weekly method.
- Decisions (Adam, 14 Dec 2026):
  - Accuracy: the page keeps one general "estimates, read for direction" line. The Port Hedland and China checks move to the methodology page as dated single comparisons with their figures (see Caveats). Remove the 10-15% range and `context_figures` accuracy numbers.
  - Tonnage Watch: Adam read Open Waters' terms and confirmed (14 Dec 2026, reconfirmed 15 Dec) that the site may show the counts. Keep the section and the Open Waters credit live. Counts and timestamps only: no vessel-level data (names, MMSI, positions, dimensions) is ever published.
  - Panama wording: "Capesizes can't transit Panama fully laden".
  - Headlines lead with the 28-day year-on-year move; the last-7-days move becomes the secondary line (replaces the >10% switch in `dbm_style.finding`).

### Priority 2: Resolve historical data infrastructure
- Retrieve available historical PortWatch observations once, respecting API limits.
- Cache historical datasets locally or in the repo, subject to data permissions and practical file sizes.
- On later updates fetch only recent observations, with an overlap for revisions.
- Lightweight validation, deduplication and error handling.
- Support periodic historical reconciliation.
- Keep the last valid dataset when an update fails.
- No unnecessary database infrastructure.

### Priority 3: Meaningful historical context
- Add seasonal comparisons to the existing physical trade flow charts, using comparable complete historical years (investigate 2023 to 2025 first).
- Show current year activity, the historical seasonal average, the historical min to max range, and % deviation from the seasonal average.
- Let users toggle comparison series where appropriate.
- Document the treatment of missing data, leap years, AIS coverage changes and historical anomalies.

### Priority 4: Iron ore tonne-mile proxy
- From the existing Australian and Brazilian iron ore export proxies, calculate indicative laden tonne-mile activity using documented representative distances to China.
- Show Australian and Brazilian contributions, combined modelled tonne-miles, historical and seasonal comparisons, and changes in geographical cargo mix.
- Explain the commercial implications for Capesize demand, stating the model's assumptions and limits.
- Never present it as a measurement of actual voyages or of total Capesize demand.

### Priority 5: Put the commercial call first
- Every weekly report opens with a clear freight market view: where appropriate, direction, time horizon, commercial rationale, supporting physical indicators, and principal risks and invalidating conditions.
- Keep qualitative Panamax commentary where reliable quantitative prices are unavailable.
- The freight snapshot shows only independently verifiable assessments, initially the BDI and Capesize 182 5TC, each with its exact observation date and source.
- Never fill missing benchmarks with estimates.

### Priority 6: The Call Ledger
- A permanent record of published freight market calls. For objectively scoreable calls record: publication date, market and benchmark, direction, evaluation horizon, predefined success criterion, baseline observation, commercial rationale, confidence, final outcome and supporting source.
- Statuses: pending, correct, incorrect, unscorable. Only objectively resolved calls count in aggregate accuracy statistics.
- Never edit calls after publication, redefine success criteria or remove unsuccessful predictions.
- Start simple: structured content files that fit the existing site architecture. Link it with the weekly research archive.
- Call rules (fixed 14 Dec 2026; benchmark changed from the Capesize 182 5TC to the BCI on 15 Dec 2026, and to a 5-day Firmer/Steady/Softer call on 15 Dec 2026, both before any call was published):
  - One standard scored call per note. Benchmark: the Baltic Capesize Index (BCI) close, in index points. It is published free every Baltic trading day, so every call can be scored.
  - Keep quoting the Capesize 182 5TC in $/day in commentary when available, but score calls only on the BCI.
  - Direction: Firmer, Steady or Softer. A call may add a bias (e.g. "Steady, downside bias"), but it is scored on the direction alone.
  - Conviction: low, moderate or high. No probabilities.
  - Baseline = the latest BCI close published before the note is posted.
  - Outcome = the BCI close 5 Baltic trading days after the baseline close; if there is no close that day, the next available close. Baltic trading days follow the Baltic Exchange's yearly "Baltic Indices: Non publication dates" PDF (balticexchange.com, the BDI/BCI row).
  - Outcomes, from the change between baseline and outcome, with a provisional +/-5% neutral band: Firmer = a rise of more than 5%; Softer = a fall of more than 5%; Steady = within +/-5% (inclusive).
  - A call is correct only if the outcome matches the called direction; otherwise incorrect.
  - The archive records, for every call, the actual % move from baseline to outcome and whether the call was right.
  - Baseline and outcome closes are sourced from Trading Economics' dated Baltic news story for that day (a /commodity/baltic/news/ link), not a page that only shows the latest close.
- Call 1 (note of Wed 16 Dec 2026, Week 51):
  - Call: Steady, downside bias, low conviction.
  - Baseline: BCI 5,078 points, close of Tue 15 Dec 2026. Source: Trading Economics, "Baltic Dry Index Falls to Near 2-Week Low" (15 Dec 2026: Capesize index 5,078, down 0.1%), https://tradingeconomics.com/commodity/baltic/news/609854. Confirmed: the note posted Wed 16 Dec 2026 at 08:30 London, before the 16 Dec close was published.
  - Scored on the close of Tue 22 Dec 2026, the 5th Baltic trading day after the baseline.
  - Thresholds: Firmer if the close is 5,332 or higher (above 5,331.9); Softer if 4,824 or lower (below 4,824.1); Steady from 4,825 to 5,331.
  - Outcome: incorrect. BCI 5,410 on Tue 22 Dec 2026, +6.5% from the baseline, so Firmer. Source: Trading Economics, "Baltic Dry Index at Near 2-Week High", https://tradingeconomics.com/commodity/baltic/news/611846.

### Priority 7: Preserve Tonnage Watch
- Place it under Trade Flows > Chokepoints as a dedicated Panama bulker queue monitor, keeping its existing functionality. Done 14 Dec 2026 as section 05, right after Shipping routes; move it under Trade Flows if that navigation is built.
- Terms confirmed by Adam on 14 Dec 2026 (openwaters.io/ais/faq/license/): volunteer receiver data (ODbL) and AISHub both allow publicly displayed, credited statistics; raw ship-level positions can't be redistributed. Show counts and timestamps only: never ship names, MMSI numbers or positions.
- Document clearly the definition of waiting vessels, observation dates and coverage limits.
- Current build: `tonnage_watch.py` plus the tonnage-watch workflow, started hourly by cron-job.org (see How it runs). Source: Open Waters AIS, `wss://ais.openwaters.io/v0/stream`, coastal receivers only. Region: Panama (a 60-minute `coverage_test.py` run in Dec 2026 heard nothing off Guinea). Bulker rule v1: AIS type 70 to 79, length 180 to 240m, beam up to 33m, labelled "bulk carriers (estimated)", classified against the ships file; a ship missing a detail the rule needs is unclassified, never guessed. Upgrade to a small VPS only if needed.
- Credit line, shown wherever Tonnage Watch data appears: "Contains information from the Open Waters AIS volunteer database. Data: AISHub contributors."

### Priority 8: Conditional bauxite investigation
- Briefly assess Guinea bauxite export coverage. If PortWatch materially misses offshore loadings and cannot support a representative indicator, drop the feature for now.
- Never add an incomplete commodity series just to widen coverage.

### Implementation principles
- Work incrementally. Reuse existing code and infrastructure. Preserve the existing design.
- The commercial view comes before generic research commentary.
- Never invent missing market data. Never conceal unsuccessful market calls.
- No unnecessary architectural changes. No paid data subscriptions.
- Make the site more commercially useful, historically informative and accountable without much more operating complexity.

### Later (not in the current roadmap)
- Ballaster tracking: with coastal-only AIS, detect low-draught departures from China and Singapore plus broadcast destinations.
