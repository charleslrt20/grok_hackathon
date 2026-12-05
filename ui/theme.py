"""Look and feel: the Commonwealth's Mayflower design system (what mass.gov and MassDOT pages use).

Tokens come from github.com/massgov/mayflower (packages/assets/scss/00-base/_colors.scss,
_color-tokens.scss, _variables.scss): Bay Blue primary, Noto Sans, #141414 text, #DCDCDC
borders, #F2F2F2 section greys, square-ish buttons. No state seal or MassDOT logo: this is a
prototype, and the seal's use is regulated, so it must not pass for an official state page.

Noto Sans loads from Google Fonts; if a government network blocks it the stack falls back
to Helvetica/Arial, as Mayflower's own stack does. Everything is CSS on top of Streamlit.
"""

import html

import streamlit as st

# Mayflower tokens
BAY_BLUE = "#14558f"  # c-primary, link text
BAY_BLUE_DARK = "#0e3c64"  # primary darker
BAY_BLUE_DARKEST = "#0a2b48"
BAY_BLUE_LIGHTEST = "#e8eef4"  # selected / tinted backgrounds
GREEN = "#388557"  # Berkshires Green: success
GREEN_LIGHTEST = "#d7e7dd"
YELLOW = "#f6c51b"  # Duckling Yellow: highlight, warning
YELLOW_DARK = "#ac8a13"
YELLOW_LIGHTEST = "#fef9e8"
RED = "#cd0d0d"  # Error Red
RED_LIGHTEST = "#fcf3f3"
INK = "#141414"
MUTED = "#535353"
GREY = "#707070"
LINE = "#dcdcdc"
SECTION = "#f2f2f2"
FOCUS = "#3e94cf"

URGENCY_COLOR = {
    "Immediate": RED,
    "ASAP": "#c75000",  # Mayflower has no orange; a darkened amber that keeps 4.5:1 on white
    "Prioritize": YELLOW_DARK,
    "Schedule": GREY,
    None: "#9a9a9a",
}
URGENCY_DOT = {"Immediate": "🔴", "ASAP": "🟠", "Prioritize": "🟡", "Schedule": "⚪", None: "⚪"}
LABEL_COLOR = {"PUBLIC": GREEN, "DERIVED": BAY_BLUE, "SIMULATED": "#7b630e"}

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Noto+Sans:wght@400;500;600;700&display=swap');
:root {{ --ink:{INK}; --muted:{MUTED}; --line:{LINE}; --accent:{BAY_BLUE}; --section:{SECTION}; }}
html, body, .stApp, [class*="css"], button, input, textarea, select {{
  font-family: "Noto Sans VF", "Noto Sans", "Helvetica", "Arial", sans-serif;
}}
.stApp {{ background: #fff; color: var(--ink); }}
[data-testid="stMain"] {{ overflow-x: hidden; }}
.block-container {{ max-width: 1400px; padding-top: 0; padding-bottom: 4rem; }}
header[data-testid="stHeader"] {{ display: none; }}  /* it sat over the top bar and ate clicks */
#MainMenu, footer, [data-testid="stAppDeployButton"] {{ display: none !important; }}
p, li, label, .stMarkdown {{ font-size: 1rem; line-height: 1.5; }}
h1, h2, h3 {{ color: var(--ink); font-weight: 700; }}
a {{ color: var(--accent); }}

/* buttons: Mayflower is flat, near-square, bold */
.stButton button, .stDownloadButton button, [data-testid="stPopover"] button, .stFormSubmitButton button {{
  border-radius: 3px; font-weight: 600; min-height: 2.6rem; border: 2px solid var(--accent); color: var(--accent);
  background: #fff;
}}
.stButton button:hover, .stDownloadButton button:hover, [data-testid="stPopover"] button:hover {{
  background: {BAY_BLUE_LIGHTEST}; color: {BAY_BLUE_DARK}; border-color: {BAY_BLUE_DARK};
}}
button[kind="primary"], [data-testid="stBaseButton-primary"] {{
  background: var(--accent) !important; border-color: var(--accent) !important; color: #fff !important;
}}
button[kind="primary"]:hover, [data-testid="stBaseButton-primary"]:hover {{
  background: {BAY_BLUE_DARK} !important; border-color: {BAY_BLUE_DARK} !important;
}}
button:focus-visible {{ outline: 3px solid {FOCUS} !important; outline-offset: 2px; }}

/* segmented controls / pills / inputs: Bay Blue, not Streamlit's red */
button[data-variant="segmented_control"][data-selected="true"], button[data-variant="pills"][data-selected="true"] {{
  background:{BAY_BLUE_LIGHTEST} !important; border-color: var(--accent) !important; color: var(--accent) !important;
  font-weight:600; }}
button[data-variant="segmented_control"] {{ min-height:2.5rem; padding: 0 1rem; border-radius:3px; }}
[data-baseweb="input"], [data-baseweb="select"] > div {{ border-radius: 3px !important; }}
[data-baseweb="input"]:focus-within, [data-baseweb="base-input"]:focus-within, [data-testid="stTextInputRootElement"]:focus-within,
[data-baseweb="select"] > div:focus-within {{ border-color: var(--accent) !important; }}
[data-testid="stTextInput"] input {{ font-size:1rem; }}

/* == header, after mass.gov: black strip, blue menu bar, grey brand bar, green banner, grey tabs ==
   Each band is full-bleed; its content lines up with the page (1400 max - 2 x 5rem gutters = 1240). */
.st-key-mgstrip, .st-key-bluebar, .st-key-mghead, .st-key-banner, .st-key-tabbar {{
  width: 100vw !important; max-width: 100vw; margin-left: calc(50% - 50vw);
  padding-left: max(1rem, calc(50vw - 620px)); padding-right: max(1rem, calc(50vw - 620px)); }}
.st-key-mgstrip, .st-key-bluebar, .st-key-mghead, .st-key-banner, .st-key-tabbar {{ margin-top: -1rem; }}
.st-key-mgstrip {{ background:{INK}; padding-top:.45rem; padding-bottom:.45rem; }}
.st-key-mgstrip p {{ color:#fff; font-size:.95rem; margin:0; }}
.st-key-mgstrip [data-testid="stElementContainer"], .st-key-mgstrip .stMarkdown,
.st-key-mgstrip [data-testid="stMarkdownContainer"] {{ margin:0 !important; padding:0 !important; }}
.st-key-bluebar {{ background:{BAY_BLUE}; padding-top:.45rem; padding-bottom:.45rem; }}
.st-key-bluebar [data-testid="stPopover"] button {{ background:transparent !important; border:none !important;
  color:#fff !important; font-size:1.3rem; font-weight:700; padding-left:0; min-height:2.4rem; }}
.st-key-bluebar [data-testid="stPopover"] button:hover {{ text-decoration: underline; }}
.st-key-bluebar [data-testid="stPopover"] button p {{ font-size:1.35rem; font-weight:700; }}
.st-key-bluebar [data-baseweb="select"] > div, .st-key-bluebar [data-baseweb="input"] {{ background:#fff; border-color:#fff; }}
.st-key-mghead {{ background:{SECTION}; padding-top:1.6rem; padding-bottom:1.6rem; }}
.mg-brand {{ display:flex; align-items:center; gap:.7rem; }}
.mg-brand span {{ color:{GREEN}; font-size:2.3rem; font-weight:600; letter-spacing:-.01em; line-height:1; }}
.st-key-mghead [data-testid="stTextInput"] [data-baseweb="input"] {{ border:2px solid {LINE} !important; border-right:none !important;
  background:#fff; border-radius:0 !important; height:3.3rem; }}
.st-key-mghead [data-testid="stTextInput"] input {{ font-style: italic; font-size:1.1rem; background:#fff; }}
.st-key-search_btn button {{ border:2px solid {LINE} !important; border-radius:0 !important; background:#fff !important;
  color:{GREEN} !important; text-transform:uppercase; letter-spacing:.12em; font-size:.95rem; min-height:3.3rem; }}
.st-key-search_btn button:hover {{ background:{GREEN_LIGHTEST} !important; }}
.st-key-banner {{ background:{GREEN}; color:#fff; padding-top:2rem; padding-bottom:2.2rem; gap:.6rem; }}
.mg-title {{ font-size:2.75rem; font-weight:600; line-height:1.15; color:#fff; }}
.mg-title small {{ font-size:1.15rem; font-weight:500; text-transform:uppercase; letter-spacing:.02em; margin-left:.3rem; }}
.mg-sub {{ font-size:1.1rem; color:#fff; max-width:820px; margin-top:.4rem; }}
.st-key-banner_read button {{ background:#fff !important; color:{BAY_BLUE} !important; border:none !important; border-radius:0 !important;
  text-transform:uppercase; letter-spacing:.12em; font-size:1rem; padding:.65rem 1.4rem; margin-top:.6rem;
  box-shadow: 0 .25rem .5rem rgba(0,0,0,.25); }}
.st-key-banner_read button:hover {{ background:{BAY_BLUE_LIGHTEST} !important; }}

/* tab bar: the grey mass.gov sub-nav, underline on the active tab */
.st-key-tabbar {{ background:{SECTION}; margin-bottom:1.6rem; gap:0; box-shadow: 0 .25rem .5rem rgba(0,0,0,.12); }}
.st-key-tabbar [data-testid="stHorizontalBlock"] {{ gap: .25rem; align-items: flex-end; }}
.st-key-tabbar [data-testid="stColumn"] {{ width:auto !important; flex: 0 0 auto !important; min-width:0; }}
.st-key-tabbar .stButton button, .st-key-tabbar [data-testid="stPopover"] button {{
  border: none !important; border-bottom: 4px solid transparent !important; border-radius: 0 !important;
  background: transparent !important; color: var(--ink) !important; font-size: 1.15rem; font-weight: 500;
  padding: .9rem 1.4rem .75rem; text-transform:none; letter-spacing:0; min-height: 0; box-shadow:none !important; }}
.st-key-tabbar .stButton button:hover, .st-key-tabbar [data-testid="stPopover"] button:hover {{
  color: var(--accent) !important; background: #e6e6e6 !important; }}
.st-key-tabbar button[kind="primary"], .st-key-tabbar [data-testid="stBaseButton-primary"] {{
  color: var(--accent) !important; border-bottom-color: var(--accent) !important; background: transparent !important; }}
.st-key-tabbar [data-testid="stColumn"]:has(.more-on) [data-testid="stPopover"] button {{ color: var(--accent) !important; border-bottom-color: var(--accent) !important; }}

/* "More" menu items: plain left-aligned links, not outlined boxes */
[class*="st-key-more_"] button {{ border: none !important; justify-content: flex-start; background: transparent !important;
  color: var(--accent) !important; font-weight: 600; min-height: 2.3rem; }}
[class*="st-key-more_"] button:hover {{ background: {BAY_BLUE_LIGHTEST} !important; }}
[class*="st-key-more_"] button > div {{ justify-content: flex-start; width: 100%; }}

/* notices */
.sim-bar {{ background:{YELLOW_LIGHTEST}; border-left:6px solid {YELLOW}; color:{INK};
  padding:.5rem .9rem; font-size:.92rem; margin:-.6rem 0 1.4rem 0; }}
.howto {{ color:var(--muted); font-size:1rem; margin:-.6rem 0 1.2rem 0; max-width: 820px; }}

/* page titles: Mass.gov comp-heading with the short yellow rule under it */
.sec {{ margin: .2rem 0 1rem 0; }}
.sec .t {{ font-size:1.75rem; font-weight:700; color:var(--ink); line-height:1.2; }}
.sec .t::after {{ content:""; display:block; width:60px; height:4px; background:{YELLOW}; margin-top:.45rem; }}
.sec span {{ display:block; color:var(--muted); font-size:1rem; margin-top:.5rem; }}
.sec.small .t {{ font-size:1.3rem; }}
.sec.small .t::after {{ width:40px; height:3px; }}

/* map placeholder */
.mapph {{ height: 560px; border:1px solid var(--line); position:relative; overflow:hidden;
  background:
    repeating-linear-gradient(0deg, #ececec 0 1px, transparent 1px 40px),
    repeating-linear-gradient(90deg, #ececec 0 1px, transparent 1px 40px), {SECTION}; }}
.mapph .msg {{ position:absolute; inset:0; display:flex; flex-direction:column; align-items:center;
  justify-content:center; color:var(--muted); gap:.3rem; }}
.mapph .msg b {{ color:var(--ink); font-size:1.15rem; }}
.mapph .legend {{ position:absolute; right:14px; top:14px; background:#fff; border:1px solid var(--line);
  padding:.6rem .8rem; font-size:.9rem; line-height:1.7; }}
.dot {{ display:inline-block; width:10px; height:10px; border-radius:50%; margin-right:.45rem; vertical-align:middle; }}

/* urgent report cards: white, grey border, urgency colour on top */
[class*="st-key-card_"] {{ background:#fff; border:1px solid var(--line); border-top-width:6px;
  padding: 1.1rem 1.2rem 1.1rem 1.2rem; gap:.55rem; box-shadow: 0 .25rem .5rem rgba(0,0,0,.08); }}
.c-top {{ display:flex; justify-content:space-between; align-items:center; gap:.5rem; }}
.pill {{ display:inline-block; padding:.15rem .6rem; border-radius:3px; font-size:.8rem; font-weight:700; color:#fff;
  letter-spacing:.02em; text-transform:uppercase; }}
.c-date {{ color:var(--muted); font-size:.86rem; }}
.c-bridge {{ font-size:1.5rem; font-weight:700; margin-top:.5rem; line-height:1.25; padding-bottom:.15rem; }}
[class*="st-key-cmap_"] {{ margin-top:.25rem; }}
[class*="st-key-cmap_"] button p {{ font-size:.95rem; }}
.c-place {{ color:var(--muted); font-size:.95rem; margin-top:.1rem; }}
.c-bridge span {{ font-size:1.05rem; font-weight:500; color:var(--muted); margin-left:.35rem; }}
.c-head {{ font-size:1rem; margin-top:.5rem; min-height:3em; display:-webkit-box; -webkit-line-clamp:2;
  -webkit-box-orient:vertical; overflow:hidden; }}
.chips {{ display:flex; flex-wrap:wrap; gap:.35rem; margin-top:.55rem; min-height:1.6rem; }}
.chip {{ font-size:.82rem; padding:.15rem .55rem; border-radius:3px; background:var(--section); color:{MUTED}; }}
.chip.red {{ background:{RED_LIGHTEST}; color:{RED}; font-weight:600; }}
.chip.amber {{ background:{YELLOW_LIGHTEST}; color:#7b630e; }}
.chip.green {{ background:{GREEN_LIGHTEST}; color:#214f34; }}
.c-cost {{ font-size:1.05rem; font-weight:700; margin-top:.6rem; padding-bottom:1rem; }}
.c-cost span {{ color:var(--muted); font-weight:400; font-size:.88rem; }}

/* generic white panel */
[class*="st-key-panel_"] {{ background:#fff; border:1px solid var(--line); padding:1rem 1.2rem; }}

/* review view: the cited page stays in view while scrolling the steps */
.st-key-panel_page {{ position: sticky; top: 1rem; background: var(--section); }}
[data-testid="stColumn"]:has(.st-key-panel_page) {{ align-self: flex-start; position: sticky; top: 1rem; }}
.rv-title {{ font-size:2.25rem; font-weight:700; line-height:1.15; margin-top:.6rem; }}
.rv-title span {{ font-size:1.2rem; font-weight:500; color:var(--muted); margin-left:.4rem; }}
.rv-meta {{ color:var(--muted); margin:.3rem 0 .2rem 0; }}
.st-key-rv_map {{ margin-bottom:.8rem; }}
.stepnum {{ display:flex; align-items:center; gap:.6rem; font-size:1.2rem; font-weight:700; margin:.1rem 0 .5rem 0; }}
.stepnum i {{ font-style:normal; width:28px; height:28px; border-radius:50%; background:var(--accent); color:#fff;
  display:flex; align-items:center; justify-content:center; font-size:.9rem; }}
.quote {{ border-left:4px solid var(--accent); background:{BAY_BLUE_LIGHTEST}; padding:.7rem .9rem; font-size:1.05rem; }}
.src {{ color:var(--muted); font-size:.88rem; margin-top:.35rem; margin-bottom:.6rem; }}
.conf {{ border-left:6px solid {RED}; background:{RED_LIGHTEST}; padding:.7rem .9rem; margin-bottom:.5rem; }}
.conf.warn {{ border-left-color:{YELLOW}; background:{YELLOW_LIGHTEST}; }}
.conf.info {{ border-left-color:{BAY_BLUE}; background:{BAY_BLUE_LIGHTEST}; }}
.conf b {{ display:block; margin-bottom:.15rem; }}
.conf .src {{ margin-top:.25rem; margin-bottom:0; }}
.big-cost {{ font-size:2.1rem; font-weight:700; line-height:1.1; }}
.tag {{ display:inline-block; font-size:.72rem; font-weight:700; letter-spacing:.05em; padding:.05rem .4rem;
  border-radius:2px; color:#fff; vertical-align:middle; }}
.signed {{ border-left:6px solid {GREEN}; background:{GREEN_LIGHTEST}; color:#1c432c; padding:.7rem .9rem; }}
.signed.rej {{ border-left-color:{RED}; background:{RED_LIGHTEST}; color:#7f1d1d; }}

/* cost bars (work orders page) */
.bar {{ height:12px; background:{BAY_BLUE_LIGHTEST}; overflow:hidden; }}
.bar i {{ display:block; height:100%; background:var(--accent); }}
.barrow {{ display:grid; grid-template-columns: 160px 1fr 190px; gap:.8rem; align-items:center; margin:.35rem 0; font-size:.95rem; }}


/* mass.gov buttons: uppercase, letter-spaced */
[data-testid="stBaseButton-primary"] {{ text-transform:uppercase; letter-spacing:.08em; font-size:.92rem; border-radius:0 !important; }}
.st-key-tabbar [data-testid="stBaseButton-primary"] {{ text-transform:none; letter-spacing:0; font-size:1.15rem; }}
/* tertiary buttons read as links */
[data-testid="stBaseButton-tertiary"] {{ color:var(--accent) !important; padding:0 !important; min-height:0 !important;
  border:none !important; background:transparent !important; box-shadow:none !important;
  text-decoration: underline; text-underline-offset: 3px; font-weight:500; justify-content:flex-start; text-align:left; }}
[data-testid="stBaseButton-tertiary"]:hover {{ color:{BAY_BLUE_DARK} !important; }}
[data-testid="stBaseButton-tertiary"]:disabled {{ color:{GREY} !important; text-decoration:none; }}

/* Mass511 pills for filters */
button[data-variant="segmented_control"] {{ border-radius:999px !important; border:1.5px solid {GREY} !important;
  margin-right:.45rem; background:#fff; color:{INK}; }}
[data-testid="stButtonGroup"] [role="radiogroup"], [data-testid="stButtonGroup"] > div {{ gap:.1rem; }}
button[data-variant="segmented_control"][data-selected="true"] {{ background:{MUTED} !important; border-color:{MUTED} !important;
  color:#fff !important; }}

/* map page: chart panel beside the map, "act first" list */
.st-key-mside {{ background:#fff; border:1px solid var(--line); padding:0 1.2rem 1.2rem; box-shadow: 0 .25rem .5rem rgba(0,0,0,.08); }}
.ms-h {{ text-align:center; font-size:1.3rem; font-weight:500; padding:1rem 0; margin:0 -1.2rem .4rem;
  border-bottom:2px solid var(--line); }}
.st-key-crit {{ border-left:8px solid {RED}; background:#fff; padding:.8rem 1rem; box-shadow: 0 .25rem .5rem rgba(0,0,0,.1); gap:.5rem;
  margin-top:.4rem; }}
.crit-h {{ font-size:.8rem; font-weight:700; letter-spacing:.06em; text-transform:uppercase; color:{RED}; }}
.st-key-mfilters {{ background:{SECTION}; padding:.7rem 1rem .4rem; border-top:4px solid var(--accent); margin-bottom:.3rem; }}
.st-key-mfilters label p {{ font-size:.78rem !important; font-weight:700; letter-spacing:.06em; text-transform:uppercase;
  color:{MUTED}; }}
.st-key-mfilters button[data-testid^="stBaseButton-pills"] {{ font-size:.85rem; min-height:1.9rem; padding:.1rem .65rem; }}
.st-key-crit button {{ color:{INK} !important; font-size:1.05rem; font-weight:600; }}
.st-key-panel_mapsel {{ border-top:6px solid var(--accent); margin-top:.6rem; }}
.ms-rep {{ font-size:.95rem; margin-top:.5rem; padding-top:.5rem; border-top:1px solid var(--line); }}

/* tables */
[data-testid="stDataFrame"] {{ border:1px solid var(--line); }}

/* == layout fixes from the visual audit (Louis) == */
/* header bands line up with the page content at every width (content has 5rem side padding below 1400px) */
.st-key-mgstrip, .st-key-bluebar, .st-key-mghead, .st-key-banner, .st-key-tabbar {{
  padding-left: max(5rem, calc(50vw - 620px)) !important; padding-right: max(5rem, calc(50vw - 620px)) !important; }}
@media (max-width: 735px) {{
  .st-key-mgstrip, .st-key-bluebar, .st-key-mghead, .st-key-banner, .st-key-tabbar {{
    padding-left: 1rem !important; padding-right: 1rem !important; }} }}
/* Streamlit 1.68 text inputs: stTextInputRootElement (the old data-baseweb="input" no longer exists) */
.st-key-search [data-testid="stTextInputRootElement"] {{ height:3.3rem; border:2px solid {LINE} !important;
  border-right:none !important; border-radius:0 !important; background:#fff; }}
.st-key-search input {{ background:#fff; }}
.st-key-search_btn button {{ height:3.3rem; }}
.st-key-bluebar [data-testid="stTextInputRootElement"] {{ background:#fff; border-color:#fff; }}
.st-key-bluebar input {{ background:#fff; }}
.st-key-bluebar [data-testid="stSelectbox"] div:has(> input) {{ background:#fff; border-color:#fff; }}
.st-key-search_btn button {{ white-space:nowrap; }}
@media (max-width: 1200px) {{ .st-key-search_btn button {{ letter-spacing:.04em; padding-left:.4rem; padding-right:.4rem; }} }}
/* the active-"More" marker must not add height to the tab bar */
.st-key-tabbar [data-testid="stElementContainer"]:has(.more-on) {{ position:absolute; width:0; height:0; margin:0; overflow:hidden; }}
/* card title: room between the bridge number and the map link; dates never break mid-date */
[class*="st-key-cmap_"] {{ margin-top:.2rem; }}
.c-top {{ flex-wrap:wrap; row-gap:.35rem; }}
.c-date {{ white-space:nowrap; }}
/* room at the bottom so the Ask Grok bubble never covers the last row */
.block-container {{ padding-bottom: 7rem; }}
/* Next steps panel (ui/actions.py) */
.st-key-panel_next {{ background:#fff; border:1px solid var(--line); border-top:6px solid var(--accent); padding:1rem 1.2rem;
  margin-top:1rem; }}
.act-row {{ border-left:3px solid var(--line); padding:.35rem .7rem; margin:.35rem 0; line-height:1.45; }}
.act-row .src {{ margin-bottom:0; }}
.act-sum {{ background:{BAY_BLUE_LIGHTEST}; border-left:4px solid var(--accent); padding:.7rem .9rem; margin:.5rem 0; }}
/* bridge story timeline */
.tl {{ position:relative; margin:.4rem 0 .6rem .35rem; padding-left:1.4rem; border-left:2px solid var(--line); }}
.tl-item {{ position:relative; padding:.1rem 0 .9rem 0; line-height:1.45; }}
.tl-item::before {{ content:""; position:absolute; left:calc(-1.4rem - 7px); top:.3rem; width:12px; height:12px;
  border-radius:50%; background:#fff; border:3px solid var(--accent); }}
.tl-change::before {{ border-color:#C77700; }}
.tl-work_order::before {{ border-color:#2E7D32; }}
.tl-date {{ color:var(--muted); font-size:.82rem; font-weight:600; letter-spacing:.02em; }}
.tl-title {{ font-weight:700; }}
.tl-title .chip {{ font-size:.72rem; margin-left:.35rem; vertical-align:middle; }}
.srcfold {{ margin:.25rem 0 .45rem 0; }}
.srcfold summary {{ cursor:pointer; color:var(--accent); font-size:.85rem; width:fit-content; user-select:none; }}
.srcfold summary:hover {{ text-decoration:underline; }}
.srcfold[open] summary {{ margin-bottom:.15rem; }}
.srcfold .src {{ margin:.15rem 0 0 0; }}
.conf .srcfold {{ margin:.3rem 0 0 0; }}
/* source previews (ui/docview.py): click a source line to see the cited part of the page, highlighted */
.srcitem > summary {{ cursor:pointer; list-style:none; }}
.srcitem > summary::-webkit-details-marker {{ display:none; }}
.srcitem > summary:hover {{ background:{BAY_BLUE_LIGHTEST}; }}
.dp-cue {{ color:var(--accent); font-weight:600; font-size:.8rem; margin-left:.45rem; white-space:nowrap; }}
.dp-cue::after {{ content:" ▸"; }}
.srcitem[open] .dp-cue::after {{ content:" ▾"; }}
.srcitem[open] .dp-cue {{ font-size:0; }} .srcitem[open] .dp-cue::after {{ font-size:.8rem; content:"Hide ▾"; }}
.dp {{ margin:.35rem 0 .7rem 0; max-width:680px; }}
.dp-band {{ position:relative; overflow:hidden; border:1px solid {LINE}; background:#fff;
  box-shadow:0 1px 4px rgba(0,0,0,.12); }}
.dp-page {{ position:relative; }}
.dp-page img {{ width:100%; display:block; }}
.dp-hl {{ position:absolute; background:rgba(255,205,0,.42); box-shadow:0 0 0 2px rgba(214,150,0,.9);
  border-radius:2px; pointer-events:none; }}
.dp-bar {{ display:flex; gap:.5rem; align-items:center; flex-wrap:wrap; margin-top:.45rem; }}
.dp-btn, .dp-btn:visited {{ display:inline-block; border:2px solid var(--accent); color:var(--accent) !important;
  background:#fff; padding:.15rem .7rem; font-size:.85rem; font-weight:700; text-decoration:none !important; }}
.dp-btn:hover {{ background:{BAY_BLUE_LIGHTEST}; }}
.dp-btn.primary, .dp-btn.primary:visited {{ background:var(--accent); color:#fff !important; }}
.dp-btn.primary:hover {{ filter:brightness(1.12); }}
.dp-note {{ font-size:.8rem; color:{MUTED}; }}
.dp-row {{ border-collapse:collapse; font-size:.82rem; background:#fff; border:1px solid {LINE}; margin:.2rem 0 0 0; }}
.dp-row th, .dp-row td {{ padding:.15rem .55rem; border-bottom:1px solid {LINE}; text-align:left; vertical-align:top; }}
.dp-row th {{ color:{MUTED}; font-weight:600; white-space:nowrap; }}
.dp-row tr.dp-key {{ background:rgba(255,205,0,.35); }}
.dp-full {{ border:1px solid {LINE}; box-shadow:0 1px 4px rgba(0,0,0,.12); max-width:900px; margin:.3rem 0 1.2rem 0; }}
.dp-full.dp-cited {{ border:3px solid #d69600; }}
.dp-pno {{ font-size:.82rem; font-weight:700; letter-spacing:.04em; text-transform:uppercase; color:{MUTED}; }}
[data-testid="stButtonGroup"] > div:has(> button[data-variant="pills"]) {{ gap:.45rem; flex-wrap:wrap; }}
</style>
"""


def inject() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def esc(s) -> str:
    return html.escape("" if s is None else str(s))


def tag(label: str) -> str:
    """Small coloured PUBLIC / DERIVED / SIMULATED tag."""
    return f'<span class="tag" style="background:{LABEL_COLOR.get(label, GREY)}">{esc(label)}</span>'


def fold_sources(items: list[str], label: str | None = None) -> str:
    """Sources behind a small clickable 'Source' toggle (HTML <details>), so pages stay easy to read."""
    items = [i for i in items if i]
    if not items:
        return ""
    label = label or ("Source" if len(items) == 1 else f"{len(items)} sources")
    return f'<details class="srcfold"><summary>{label}</summary>{"".join(items)}</details>'


def urgency_pill(u: str | None) -> str:
    return f'<span class="pill" style="background:{URGENCY_COLOR[u]}">{esc(u or "Urgency not stated")}</span>'


def card_bar_css(key: str, urgency: str | None) -> str:
    return f"<style>.st-key-{key}{{border-top-color:{URGENCY_COLOR[urgency]} !important;}}</style>"


def section(title: str, sub: str = "", small: bool = False) -> None:
    """Page or section title with the Mass.gov yellow rule, and an optional grey line under it."""
    sub_html = f"<span>{esc(sub)}</span>" if sub else ""
    st.markdown(f'<div class="sec{" small" if small else ""}"><div class="t">{esc(title)}</div>{sub_html}</div>',
                unsafe_allow_html=True)
