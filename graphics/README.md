# LinkedIn market graphic

A 1080 × 1350 PNG for the weekly LinkedIn note. It shows the freight call, where
the BCI stands and what is driving the call. It is a local tool only: it isn't
part of the site, isn't deployed (Vercel serves `site/` alone), and doesn't call
PortWatch or touch the build workflow.

```bash
python graphics/make_graphic.py
```

That exports the latest call in `calls.json` to
`graphics/exports/dcl-<year>-w<week>.png`. The week is the ISO week of the
call's `published` date. Earlier editions are never overwritten; to redo this
week's file after a correction, add `--force`. `--call N` exports an earlier
call, and `--html path.html` also saves the page for inspection.

Needs: the project's Python environment (Pillow is already in
`requirements.txt`), Google Chrome (or Chromium; set `CHROME=/path/to/chrome`
if it lives elsewhere), and a network connection for the site's Google Fonts
stylesheet. If Libre Franklin doesn't load, or anything would clip or overflow,
the export stops and writes nothing.

## Weekly update (Tuesday evening, after the market view)

1. **`bci_closes.csv`**: add a row for each new Baltic trading day: `date`,
   `bci_close`, `stated_change_pct` (the day's % change the story states) and
   `source_url` (the dated Trading Economics story,
   `https://tradingeconomics.com/commodity/baltic/news/<id>`). If a story gives
   no usable Capesize close, look for that day's Baird Maritime report: use it
   if its point change ties to the closes either side, and say so in `note`.
   Otherwise add the date with the close left blank and a `note`.
   Never estimate a close. The script recomputes every daily change and stops
   if it disagrees with the stated one by more than 0.1 points, which catches
   typos.
2. **`calls.json`**:
   - Score last week's call: set its `outcome` to the close on `scored_on`
     (`date`, `value`, `source`, `url`). If no close can be found, set
     `unscorable_reason` instead. Change nothing else in a published call.
   - Append this week's call with the next `id`: `published` (Wednesday's
     date), `direction` (Firmer, Steady or Softer), `bias` (upside, downside or
     null), `conviction` (low, moderate or high), `baseline` (the latest close
     before posting, with its story), `scored_on` (the 5th Baltic trading day
     after the baseline, per the Baltic Exchange non-publication dates) and 1
     to 3 `drivers` (label of up to 12 characters, text of up to 80).
3. **`market_view.json`**: as usual. If it is for the same week and lists
   "Baltic Capesize Index", that value must equal the call's baseline, or the
   export stops.
4. Run `python graphics/make_graphic.py`, open the PNG, and commit it with the
   data files.

## What it reads, and what is computed

| Shown | From |
| --- | --- |
| Brand, tagline, logo, colours, font | `dbm_style.py` (the site's own settings) |
| Week and year | ISO week of the call's `published` date |
| Vessel class, call, bias, conviction, drivers | the call in `calls.json` |
| Benchmark close and date | the call's `baseline`, checked against `bci_closes.csv` and `market_view.json` |
| Steady range (or the Firmer/Softer threshold) | computed from the baseline and `neutral_band_pct` (±5%, inclusive) |
| Assessment date | the call's `scored_on` |
| Chart | `bci_closes.csv`: up to 20 sessions ending on the baseline. If one has no verified close, the window starts after it when 10 or more sessions remain; otherwise the line is left broken and a note says so. Never interpolated. A lone close just before a gap at the start is left off, so it doesn't show as a stray dot. The axis always spans at least 15% of the index level, so small moves aren't magnified. |
| Previous call result | the call before it in `calls.json`; absent for Call 1 |
| Source line | `closes_source` in `calls.json` |

Each published call keeps its own `neutral_band_pct` and `horizon_trading_days`,
so if the provisional ±5% band changes later, past calls are still scored on
the rule they were published under.

## Layout rules

Headline on at most two lines. When the page is full (a third driver, a
previous-call line, a gap note), the chart gives up height first. The headline
shrinks next, to 84px, then driver text to 25px, then the headline to 76px.
Past that the export fails instead of clipping.
