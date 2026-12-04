# Dry Bulk Monitor: brand files for Replit

## What goes where

Upload everything into the root of your Replit project, keeping the folders:

```
dbm_style.py                 all the styling (colours, fonts, header, cards, charts, footer)
.streamlit/config.toml       Streamlit theme colours
assets/brand/dbm-favicon.png the browser tab icon (DBM)
assets/brand/logos/          ship icon and lockups, normal and reversed (SVG)
assets/brand/favicons/       DBM favicon at 16, 32, 180 and 512px (PNG + SVG)
```

`.streamlit` starts with a dot, so Replit may hide it. If it won't upload, create a
folder called `.streamlit` in the Files panel, then a file called `config.toml`
inside it, and paste in the contents of the one here. If a `.streamlit/config.toml`
already exists, paste the `[theme]` and `[client]` sections into it.

Nothing in here touches data fetching or calculations. The fonts (Libre Franklin)
load from Google Fonts, so there's nothing extra to install.

## Hooking it into app.py

`dbm_style.py` only draws things. app.py still fetches the data and does the maths,
then passes the finished numbers and charts to these functions:

| Function | Replaces |
| --- | --- |
| `ui.page_config()` | your `st.set_page_config(...)` line (must be the first Streamlit call) |
| `ui.setup()` | nothing; call once, straight after `page_config()` |
| `ui.masthead(last_week_end, chain)` | the title, subtitle and "Data to" line |
| `ui.glance([ui.card(...), ...])` | the "this week at a glance" st.metric row |
| `ui.section(anchor, n, kicker, ui.finding(...), dek)` | each section's st.header / st.subheader |
| `ui.cards([ui.card(label, value, unit, yoy=, wow=)])` | each section's st.metric calls |
| `ui.chart(fig, unit="Mt")` or `unit="ships", decimals=0` | `st.plotly_chart(fig, ...)` |
| `ui.caption(text)` | st.caption under each chart |
| `ui.footer(source_text)` | the source footer |

`chain` is the list of sections for the strip under the header:
`[("iron-ore", "Iron ore"), ("coal", "Steelmaking coal"), ("china", "China imports"), ("routes", "Shipping routes")]`

## Changing the look later

Every colour, font and the tagline sit in the `BRAND` dictionary at the top of
`dbm_style.py`. Change them there and the whole page follows.
