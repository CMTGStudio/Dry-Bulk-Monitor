"""
Dry Cargo Ledger: brand and presentation helpers.

Everything visual lives here: colours, fonts, the masthead, cards, chart
styling and the footer. app.py keeps all the data fetching and calculations
and only calls these functions to draw the page.

To change the look later, edit BRAND below. Nothing else needs to change.
"""

import math
from datetime import date
from html import escape
from pathlib import Path

# ---------------------------------------------------------------------------
# 1. BRAND SETTINGS: the one place to change colours, fonts and names
# ---------------------------------------------------------------------------
BRAND = {
    "name": "Dry Cargo Ledger",
    "tagline": "Dry bulk shipping, on the record.",
    "standfirst": (
        "Weekly dry bulk market intel: cargo flows out of the "
        "main load ports, arrivals into China, the routes in between, and what it "
        "means for freight."
    ),
    "author": "Adam Gormley",
    # Colours (taken from a bulk carrier's hull: black topsides, a pale
    # waterline, red-oxide bottom paint)
    "ink": "#111A22",        # hull black: text, "this year" lines
    "ink_2": "#3F4A55",      # secondary text
    "muted": "#5E6873",      # captions, labels
    "steel": "#78828B",      # "a year earlier" lines
    "ore": "#AE3A22",        # red oxide: brand accent, latest-reading dot
    "paper": "#F6F4EE",      # page background
    "raised": "#FFFFFF",     # cards
    "hairline": "#DDD8CD",   # borders, gridlines
    "wash": "#EDEAE2",       # subtle fills
    # Fonts (Google Fonts)
    "font_display": "Libre Franklin",     # wordmark, labels, big numbers
    "font_text": "Libre Franklin",        # headlines, body, chart text
}

_FONTS_URL = (
    "https://fonts.googleapis.com/css2?"
    "family=Libre+Franklin:wght@400;500;600;700&display=swap"
)


def _mark_svg(size=34):
    """Embed the final supplied ship artwork, with height given in pixels."""
    return ICON.read_text(encoding="utf-8").replace(
        "<svg ",
        f'<svg height="{size}" width="{round(size * 2.5)}" aria-hidden="true" ',
        1,
    )


FAVICON = Path(__file__).parent / "assets" / "brand" / "dcl-favicon.png"
ICON = FAVICON.parent / "logos" / "dcl-icon.svg"
ICON_PNG = FAVICON.parent / "logos" / "png" / "dcl-icon-64.png"


def page_config():
    """Call this as the very first Streamlit line in app.py (it replaces any
    existing st.set_page_config call): tab title, favicon and wide layout."""
    import streamlit as st
    st.set_page_config(
        page_title=BRAND["name"],
        page_icon=str(FAVICON) if FAVICON.exists() else None,
        layout="wide",
    )


def _html(s):
    """Render raw HTML. Lines are stripped so Markdown never treats them as code."""
    import streamlit as st
    st.markdown("".join(line.strip() for line in s.splitlines()), unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# 2. GLOBAL LOOK: fonts, colours, layout, hide Streamlit's own chrome
# ---------------------------------------------------------------------------
def stylesheet():
    """Return the existing brand stylesheet without a Streamlit dependency."""
    b = BRAND
    css = f"""
<style>
@import url('{_FONTS_URL}');
:root {{
  --ink:{b['ink']}; --ink-2:{b['ink_2']}; --muted:{b['muted']}; --steel:{b['steel']};
  --ore:{b['ore']}; --paper:{b['paper']}; --raised:{b['raised']};
  --hair:{b['hairline']}; --wash:{b['wash']};
  --display:'{b['font_display']}', 'Franklin Gothic Medium', Arial, sans-serif;
  --text:'{b['font_text']}', 'Franklin Gothic Book', Arial, sans-serif;
}}
html, body, [data-testid="stAppViewContainer"], .stApp {{
  background: var(--paper) !important; color: var(--ink);
  font-family: var(--text);
}}
[data-testid="stMarkdownContainer"], [data-testid="stMarkdownContainer"] p,
[data-testid="stMarkdownContainer"] li {{ font-family: var(--text); }}
/* hide Streamlit's own menu, header bar, toolbar and footer */
#MainMenu, footer, header[data-testid="stHeader"], [data-testid="stToolbar"],
[data-testid="stDecoration"], .stDeployButton, [data-testid="stStatusWidget"] {{
  display: none !important;
}}
/* content width and breathing room */
.block-container, [data-testid="stMainBlockContainer"] {{
  max-width: 1120px; padding-top: 2.25rem; padding-bottom: 4rem;
  padding-left: 2rem; padding-right: 2rem;
}}
@media (max-width: 640px) {{
  .block-container, [data-testid="stMainBlockContainer"] {{ padding-left: 1rem; padding-right: 1rem; padding-top: 1.25rem; }}
}}
/* masthead */
.dbm-top {{ display:flex; align-items:center; justify-content:space-between; gap:16px; flex-wrap:wrap; }}
.dbm-lock {{ display:flex; align-items:center; gap:16px; }}
.dbm-word {{ font-family:var(--display); font-weight:700; font-size:24px; letter-spacing:.04em;
  text-transform:uppercase; color:var(--ink); line-height:1; }}
.dbm-tagline {{ font-family:var(--text); font-size:12px; line-height:1.4;
  font-weight:400; color:var(--muted); margin-top:7px; }}
.dbm-market-view {{ margin:28px 0 30px; padding:18px; border:1px solid var(--hair);
  background:var(--wash); }}
.dbm-market-view .dbm-market-title {{ font-family:var(--display); font-size:16px;
  font-weight:600; line-height:1.4; color:var(--ink); margin:0 0 12px; padding:0; }}
.dbm-market-view ul {{ margin:0 0 16px; padding-left:20px; color:var(--ink-2);
  font-size:14px; line-height:1.55; }}
.dbm-market-view li + li {{ margin-top:6px; }}
.dbm-market-rates {{ display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:12px; }}
.dbm-market-rates .dbm-card-v {{ font-size:26px; }}
.dbm-market-rates .dbm-card-v small, .dbm-market-rates .dbm-card-d {{ font-size:12px; }}
.dbm-market-source {{ color:var(--muted); font-size:11px; margin-top:12px; }}
@media (max-width:640px) {{
  .dbm-market-view {{ padding:14px; }}
  .dbm-market-rates {{ grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px; }}
  .dbm-market-rates .dbm-card:last-child:nth-child(odd) {{ grid-column:1 / -1; }}
  .dbm-market-rates .dbm-card {{ padding:12px; }}
}}
.dbm-issue {{ font-family:var(--display); font-weight:600; font-size:12px; letter-spacing:.1em;
  text-transform:uppercase; color:var(--ink-2); }}
.dbm-issue b {{ color:var(--ore); font-weight:700; }}
.dbm-issue-mobile {{ display:none; }}
.dbm-rule {{ height:3px; background:var(--ink); margin:16px 0 0; }}
.dbm-rule-thin {{ height:1px; background:var(--ink); margin:3px 0 0; }}
.dbm-stand {{ display:grid; grid-template-columns: 1fr auto; gap:24px; align-items:end; margin:22px 0 6px; }}
.dbm-stand-p {{ font-size:19px; line-height:1.45; color:var(--ink); margin:0; max-width:640px; text-wrap:pretty; }}
.dbm-by {{ font-size:13px; color:var(--muted); white-space:nowrap; }}
.dbm-by b {{ color:var(--ink); font-weight:500; }}
.dbm-by a.dbm-author-link, .dbm-foot a.dbm-author-link {{
  color:inherit !important; font-weight:inherit; text-decoration:none !important;
  text-underline-offset:3px; text-decoration-thickness:1px;
}}
.dbm-by a.dbm-author-link:hover, .dbm-foot a.dbm-author-link:hover {{
  text-decoration-line:underline !important;
}}
@media (max-width: 640px) {{
  .dbm-stand {{ grid-template-columns: 1fr; gap:8px; }} .dbm-stand-p {{ font-size:17px; }}
  .dbm-word {{ font-size:19px; }}
}}
/* the steel chain strip */
.dbm-chain {{ display:flex; flex-wrap:wrap; column-gap:14px; row-gap:0; margin:24px 0 0; border-top:1px solid var(--hair); border-bottom:1px solid var(--hair); }}
.dbm-chain a {{ flex:0 0 auto; padding:11px 0; text-decoration:none !important; color:var(--ink-2) !important;
  font-family:var(--display); font-weight:600; font-size:12px; letter-spacing:.08em; text-transform:uppercase; }}
.dbm-chain a span {{ color:var(--ore); margin-right:6px; font-weight:700; }}
.dbm-chain a:hover {{ color:var(--ink) !important; }}
.dbm-chain a + a::before {{ content:'\\2192'; color:var(--steel); margin-right:14px; font-family:var(--text); }}
/* kicker + headline for each section */
.dbm-sec {{ margin:56px 0 18px; scroll-margin-top:24px; }}
.dbm-kick {{ font-family:var(--display); font-weight:700; font-size:12px; letter-spacing:.12em;
  text-transform:uppercase; color:var(--ore); }}
.dbm-h, .stApp h2.dbm-h {{ font-family:var(--text) !important; font-weight:700; font-size:30px; line-height:1.18; letter-spacing:-.015em;
  color:var(--ink); margin:6px 0 0; max-width:820px; text-wrap:balance; }}
.dbm-dek {{ font-family:var(--text); font-size:15px; line-height:1.5; color:var(--muted); margin:8px 0 0; max-width:720px; }}
.dbm-label {{ font-family:var(--display); font-weight:700; font-size:12px; letter-spacing:.1em;
  text-transform:uppercase; color:var(--ink); margin:4px 0 2px; }}
@media (max-width: 640px) {{ .dbm-h {{ font-size:24px; }} .dbm-sec {{ margin-top:40px; }}
  .dbm-cards, .dbm-cards.fit {{ grid-template-columns:repeat(2, minmax(0, 1fr)); gap:8px; }}
  .dbm-card {{ padding:12px; }} .dbm-card-v {{ font-size:28px; }} .dbm-card-v small {{ font-size:12px; }} }}
/* "at a glance" eyebrow */
.dbm-eyebrow {{ font-family:var(--display); font-weight:600; font-size:11.5px; letter-spacing:.12em;
  text-transform:uppercase; color:var(--muted); margin:30px 0 10px; }}
/* number cards */
.dbm-cards {{ display:grid; grid-template-columns:repeat(auto-fill, minmax(190px, 1fr)); gap:12px; margin:4px 0 8px; }}
.dbm-cards.fit {{ grid-template-columns:repeat(auto-fit, minmax(190px, 1fr)); }}
.dbm-card {{ background:var(--raised); border:1px solid var(--hair); padding:14px 16px 13px; min-width:0; }}
.dbm-card.lead {{ border-top:3px solid var(--ink); }}
.dbm-card-l {{ font-family:var(--display); font-weight:600; font-size:11px; letter-spacing:.1em;
  text-transform:uppercase; color:var(--muted); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
.dbm-card-v {{ font-family:var(--display); font-weight:700; font-size:34px; line-height:1.1; letter-spacing:-.02em; color:var(--ink);
  margin-top:4px; white-space:nowrap; font-variant-numeric:tabular-nums; }}
.dbm-card-v small {{ font-size:14px; font-weight:500; color:var(--muted); margin-left:5px; letter-spacing:0; }}
.dbm-card-d {{ font-size:13px; color:var(--ink-2); margin-top:4px; font-variant-numeric:tabular-nums; }}
.dbm-card-d span {{ color:var(--muted); }}
/* captions and chart notes */
.dbm-cap {{ font-family:var(--text); font-size:13.5px; line-height:1.55; color:var(--muted); max-width:760px; margin:6px 0 0; }}
.dbm-note {{ font-family:var(--text); font-size:12px; color:var(--muted); margin:-4px 0 0; }}
/* plotly containers: no extra chrome */
[data-testid="stPlotlyChart"] {{ background:transparent; }}
/* footer */
[data-testid="stExpander"] {{ border:1px solid var(--hair) !important; border-radius:0 !important; background:var(--raised); margin-top:48px; }}
[data-testid="stExpander"]:focus-within {{
  border-color:var(--hair) !important; border-radius:0 !important;
  outline:none !important; box-shadow:none !important;
}}
[data-testid="stExpander"] details,
[data-testid="stExpander"] details[open],
[data-testid="stExpander"] summary,
[data-testid="stExpander"] summary:focus,
[data-testid="stExpander"] summary:active {{
  border:0 !important; border-radius:0 !important; outline:none !important;
  box-shadow:none !important;
}}
[data-testid="stExpander"] summary:focus-visible {{
  outline:1px solid var(--hair) !important; outline-offset:-2px;
}}
[data-testid="stExpander"] summary p {{ font-family:var(--display) !important; font-weight:600; letter-spacing:.08em;
  text-transform:uppercase; font-size:12px !important; color:var(--ink); }}
[data-testid="stExpander"] p {{ font-size:14px; line-height:1.6; color:var(--ink-2); }}
.dbm-foot {{ display:flex; justify-content:space-between; align-items:center; gap:16px; flex-wrap:wrap;
  border-top:3px solid var(--ink); margin-top:24px; padding-top:14px; font-size:13px; color:var(--muted); }}
.dbm-foot .dbm-lock {{ gap:10px; }}
.dbm-foot .dbm-word {{ font-size:15px; }}
</style>
"""
    return css


def setup():
    _html(stylesheet())


# ---------------------------------------------------------------------------
# 3. MASTHEAD
# ---------------------------------------------------------------------------
def masthead_html(data_to, chain=None, routes_to=None, *, show_week=True):
    """data_to: a date or pandas Timestamp (latest ports date).
    chain: list of (anchor_id, label) for the steel-chain strip under the header."""
    b = BRAND
    if show_week:
        try:
            week = data_to.isocalendar()[1]
            date_txt = f"{data_to.day} {data_to.strftime('%b %Y')}"
            issue = f"<b>Week {week}</b> &nbsp;·&nbsp; Data to {date_txt}"
            mobile_issue = f"<b>Week {week}</b> · Ports to {data_to.day} {data_to.strftime('%b')}"
        except AttributeError:
            issue = f"Data to {data_to}"
            mobile_issue = issue
        if routes_to is not None:
            issue += f" &nbsp;·&nbsp; routes to {routes_to.day} {routes_to.strftime('%b %Y')}"
            mobile_issue += f" · Routes to {routes_to.day} {routes_to.strftime('%b')}"
    else:
        try:
            date_txt = f"{data_to.day} {data_to.strftime('%b %Y')}"
            issue = f"Ports to {date_txt}"
            mobile_issue = f"Ports to {data_to.day} {data_to.strftime('%b')}"
        except AttributeError:
            issue = f"Ports to {data_to}"
            mobile_issue = issue
        if routes_to is not None:
            issue += f" &nbsp;·&nbsp; routes to {routes_to.day} {routes_to.strftime('%b %Y')}"
            mobile_issue += f" · routes to {routes_to.day} {routes_to.strftime('%b')}"
    links = ""
    if chain:
        links = '<nav class="dbm-chain">' + "".join(
            f'<a href="#{aid}"><span>{i:02d}</span>{label}</a>' for i, (aid, label) in enumerate(chain, 1)
        ) + "</nav>"
    return f"""
<div class="dbm-top">
<div class="dbm-lock">{_mark_svg(30)}<div><span class="dbm-word">{b['name']}</span><div class="dbm-tagline">{b['tagline']}</div></div></div>
<div class="dbm-issue"><span class="dbm-issue-desktop">{issue}</span><span class="dbm-issue-mobile">{mobile_issue}</span></div>
</div>
<div class="dbm-rule"></div><div class="dbm-rule-thin"></div>
<div class="dbm-stand"><div class="dbm-stand-p">{b['standfirst']}</div>
<div class="dbm-by">Market intel by <b><a class="dbm-author-link" href="https://www.linkedin.com/in/adamgormley" target="_blank" rel="noopener noreferrer">{b['author']}</a></b></div></div>
{links}
"""


def masthead(data_to, chain=None, routes_to=None):
    _html(masthead_html(data_to, chain, routes_to))


def market_view_html(view):
    if not view or not view.get("view"):
        return ""
    week = date.fromisoformat(view["week_of"])
    bullets = "".join(f"<li>{escape(line)}</li>" for line in view["view"])
    rates = []
    for rate in view["rates"]:
        val = rate["value"]
        val_str = f"{val:,.0f}" if float(val).is_integer() else f"{val:,.1f}"
        change = rate.get("change_pct")
        if change is not None:
            arrow = "▲" if change >= 0 else "▼"
            delta_html = f'<div class="dbm-card-d">{arrow} {abs(change):.1f}% <span>w/w</span></div>'
        else:
            delta_html = ""
        rates.append(
            f'<div class="dbm-card"><div class="dbm-card-l">{escape(rate["label"])}</div>'
            f'<div class="dbm-card-v">{val_str}<small>{escape(rate["unit"])}</small></div>'
            f'{delta_html}</div>'
        )
    source = view.get("rates_source", "Baltic Exchange, as publicly reported, Friday close.")
    rate_markup = (
        '<div class="dbm-market-rates">' + "".join(rates) + "</div>"
        f'<div class="dbm-market-source">{escape(source)}</div>'
    ) if rates else ""
    return (
        '<aside class="dbm-market-view" aria-labelledby="market-view-title">'
        f'<h2 class="dbm-market-title" id="market-view-title">Market view · week of {week.day} {week:%b %Y}</h2>'
        f"<ul>{bullets}</ul>{rate_markup}</aside>"
    )


def market_view(view):
    markup = market_view_html(view)
    if markup:
        _html(markup)


# ---------------------------------------------------------------------------
# 4. NUMBER CARDS (replace st.metric: never cut off, neutral up/down)
# ---------------------------------------------------------------------------
def fmt_pct(x):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "n/a"
    arrow = "▲" if x > 0 else ("▼" if x < 0 else "■")
    return f"{arrow} {abs(x):.1f}%"


def card(label, value, unit, yoy=None, wow=None, decimals=1, lead=False, last_7=None):
    """Returns the HTML for one card. value is a number; yoy and wow are % changes."""
    v = "n/a" if value is None or (isinstance(value, float) and math.isnan(value)) else f"{value:,.{decimals}f}"
    lines = []
    if last_7 is not None and not (isinstance(last_7, float) and math.isnan(last_7)):
        v7 = f"{last_7:,.{decimals}f} {unit}"
        if wow is not None and not (isinstance(wow, float) and math.isnan(wow)):
            lines.append(f"Last 7 days: {v7} <span>({wow:+.1f}% vs previous 7 days)</span>")
        else:
            lines.append(f"Last 7 days: {v7}")
    if yoy is not None:
        lines.append(f"{fmt_pct(yoy)} <span>vs a year ago</span>")
    if last_7 is None and wow is not None:
        lines.append(f"{fmt_pct(wow)} <span>vs last week</span>")
    deltas = "".join(f'<div class="dbm-card-d">{l}</div>' for l in lines)
    cls = "dbm-card lead" if lead else "dbm-card"
    return (f'<div class="{cls}"><div class="dbm-card-l">{label}</div>'
            f'<div class="dbm-card-v">{v}<small>{unit}</small></div>{deltas}</div>')


def cards_html(card_html_list, fill_row=False):
    cls = "dbm-cards fit" if fill_row else "dbm-cards"
    return f'<div class="{cls}">' + "".join(card_html_list) + "</div>"


def cards(card_html_list, fill_row=False):
    _html(cards_html(card_html_list, fill_row))


def glance_html(card_html_list, subtitle="4-week averages"):
    return (
        f'<div class="dbm-eyebrow">This week at a glance · {subtitle}</div>'
        + cards_html(card_html_list, fill_row=True)
    )


def glance(card_html_list):
    _html(glance_html(card_html_list))


# ---------------------------------------------------------------------------
# 5. SECTIONS
# ---------------------------------------------------------------------------
def finding(subject, yoy, wow, verb="are"):
    """A headline that states the finding. Uses the year-on-year move unless
    the week-on-week move is bigger than 10%."""
    def ok(x):
        return x is not None and not (isinstance(x, float) and math.isnan(x))
    if ok(wow) and abs(wow) > 10:
        d = "up" if wow > 0 else "down"
        return f"{subject} {verb} {d} {abs(wow):.0f}% on last week"
    if ok(yoy):
        if abs(yoy) < 1:
            return f"{subject} {verb} level with a year ago"
        d = "above" if yoy > 0 else "below"
        return f"{subject} {verb} tracking about {abs(yoy):.0f}% {d} a year ago"
    return subject


def section_html(anchor, number, kicker, headline, dek=None):
    d = f'<div class="dbm-dek">{dek}</div>' if dek else ""
    return (f'<div class="dbm-sec" id="{anchor}"><div class="dbm-kick">{number:02d} · {kicker}</div>'
            f'<h2 class="dbm-h">{headline}</h2>{d}</div>')


def section(anchor, number, kicker, headline, dek=None):
    _html(section_html(anchor, number, kicker, headline, dek))


def split():
    """Two columns for a single-chart section: numbers on the left, chart on
    the right. They stack on a phone."""
    import streamlit as st
    return st.columns([1, 2.8], gap="large")


def label(text):
    _html(f'<div class="dbm-label">{text}</div>')


def caption_html(text):
    return f'<div class="dbm-cap">{text}</div>'


def caption(text):
    _html(caption_html(text))


# ---------------------------------------------------------------------------
# 6. CHARTS: one look for every chart
# ---------------------------------------------------------------------------
CHART_HEIGHT = 300
PLOTLY_CONFIG = {
    "scrollZoom": False, "doubleClick": False,
    "displayModeBar": False, "responsive": True,
}


def _is_prior(trace):
    name = (trace.name or "").lower()
    dash = getattr(trace.line, "dash", None) if hasattr(trace, "line") else None
    return bool(dash and dash != "solid") or "earlier" in name or "last year" in name or "prior" in name


def style_fig(fig, unit="Mt", decimals=1, height=CHART_HEIGHT):
    """Restyle an existing Plotly line chart in place and return it.
    Works out which line is 'a year earlier' from its dashes or its name."""
    b = BRAND
    current = None
    for tr in fig.data:
        if tr.type not in ("scatter", "scattergl"):
            continue
        tr.fill = None
        tr.mode = "lines"
        if _is_prior(tr):
            tr.line.update(color=b["steel"], width=1.5, dash="4px,3px")
            tr.name = "A year earlier"
            tr.legendrank = 2
        else:
            tr.line.update(color=b["ink"], width=2.4, dash="solid")
            tr.name = "This year"
            tr.legendrank = 1
            current = tr
        tr.hovertemplate = f"%{{y:,.{decimals}f}} {unit}<extra>%{{fullData.name}}</extra>"

    # the latest reading: a red-oxide dot with its value
    if current is not None and current.x is not None and len(current.x):
        pts = [(x, y) for x, y in zip(current.x, current.y)
               if y is not None and not (isinstance(y, float) and math.isnan(y))]
        if pts:
            x_last, y_last = pts[-1]
            fig.add_scatter(x=[x_last], y=[y_last], mode="markers", showlegend=False, hoverinfo="skip",
                            cliponaxis=False,
                            marker=dict(size=9, color=b["ore"], line=dict(color=b["raised"], width=2)))
            fig.add_annotation(x=x_last, y=y_last, text=f"<b>{y_last:,.{decimals}f}</b>", showarrow=False,
                               xanchor="left", xshift=12, yshift=0,
                               font=dict(family=f"{b['font_display']}, Arial, sans-serif", size=13, color=b["ore"]))

    fig.update_layout(
        height=height, margin=dict(l=4, r=80, t=34, b=4),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=f"{b['font_text']}, system-ui, sans-serif", size=12, color=b["muted"]),
        title=None, hovermode="x unified", dragmode=False,
        hoverlabel=dict(bgcolor=b["raised"], bordercolor=b["hairline"],
                        font=dict(family=b["font_text"], size=12, color=b["ink"])),
        legend=dict(orientation="h", x=0, xanchor="left", y=1.02, yanchor="bottom", title=None,
                    font=dict(size=12, color=b["ink_2"]), bgcolor="rgba(0,0,0,0)"),
    )
    # Keep both traces on the same visible weekly window; do not pad into January.
    axis = {}
    if current is not None and current.x is not None and len(current.x):
        dates = list(current.x)
        positions = sorted({round(i * (len(dates) - 1) / 3) for i in range(4)})
        axis = dict(type="date", range=[dates[0], dates[-1]], autorange=False,
                    tickmode="array", tickvals=[dates[i] for i in positions])
    fig.update_xaxes(showgrid=False, showline=True, linecolor=b["hairline"], linewidth=1,
                     ticks="outside", ticklen=4, tickcolor=b["hairline"], tickformat="%d %b",
                     tickangle=0, nticks=4, fixedrange=True,
                     title=None, zeroline=False, showspikes=False, **axis)
    fig.update_yaxes(showgrid=True, gridcolor=b["hairline"], gridwidth=1, zeroline=False,
                     showline=False, ticks="", title=None, side="left", fixedrange=True,
                     tickformat=f",.{decimals}f" if decimals else ",.0f")
    return fig


def chart(fig, unit="Mt", decimals=1, note=True):
    """Style and draw a chart, with the small 'axis' note under it."""
    import streamlit as st
    style_fig(fig, unit=unit, decimals=decimals)
    try:                                   # newer Streamlit
        st.plotly_chart(fig, width="stretch", config=PLOTLY_CONFIG)
    except TypeError:                      # older Streamlit
        st.plotly_chart(fig, use_container_width=True, config=PLOTLY_CONFIG)
    if note:
        _html('<div class="dbm-note">Axis does not start at zero.</div>')


# ---------------------------------------------------------------------------
# 7. FOOTER
# ---------------------------------------------------------------------------
METHOD = (
    "Weeks run Monday to Sunday. Incomplete weeks are excluded. Figures are "
    "4-week rolling averages. Data refreshes every 12 hours from IMF PortWatch."
)


def footer_html(updated_at=None):
    b = BRAND
    updated = f'<div class="dbm-updated">Updated {updated_at}</div>' if updated_at else ""
    return f"""
<div class="dbm-foot">
<div class="dbm-lock">{_mark_svg(18)}<span class="dbm-word">{b['name']}</span></div>
<div>Weekly market intel by <a class="dbm-author-link" href="https://www.linkedin.com/in/adamgormley" target="_blank" rel="noopener noreferrer">{b['author']}</a> · Data: IMF PortWatch, UN Global Platform; live vessel positions from Open Waters AIS</div>
{updated}
</div>
"""


def footer(source_text):
    import streamlit as st
    with st.expander("Sources and method"):
        st.markdown(source_text)
        st.markdown(METHOD)
    _html(footer_html())
