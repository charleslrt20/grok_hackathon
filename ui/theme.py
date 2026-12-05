"""Look and feel: calm light dashboard (Plausible-style) with Mass511-style urgency colour bars.

System fonts only (no web fonts: government networks often block them), big readable text,
high contrast. Everything is CSS on top of Streamlit, so app.py is not affected.
"""

import html

import streamlit as st

INK = "#111827"
MUTED = "#5b6472"
LINE = "#e3e6eb"
ACCENT = "#1f4fd1"

URGENCY_COLOR = {
    "Immediate": "#c81e1e",
    "ASAP": "#e8590c",
    "Prioritize": "#b88a00",
    "Schedule": "#64748b",
    None: "#94a3b8",
}
URGENCY_DOT = {"Immediate": "🔴", "ASAP": "🟠", "Prioritize": "🟡", "Schedule": "⚪", None: "⚪"}
LABEL_COLOR = {"PUBLIC": "#15803d", "DERIVED": "#1d4ed8", "SIMULATED": "#b45309"}

CSS = f"""
<style>
:root {{ --ink:{INK}; --muted:{MUTED}; --line:{LINE}; --accent:{ACCENT}; }}
html, body, .stApp, [class*="css"] {{
  font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, Roboto, "Helvetica Neue", Arial, sans-serif;
}}
.stApp {{ background: #f5f6f8; color: var(--ink); }}
.block-container {{ max-width: 1320px; padding-top: 1.2rem; padding-bottom: 4rem; }}
header[data-testid="stHeader"] {{ display: none; }}  /* it sat over the top bar and ate clicks */
#MainMenu, footer, [data-testid="stAppDeployButton"] {{ display: none !important; }}
p, li, label, .stMarkdown {{ font-size: 1.02rem; }}
h1, h2, h3 {{ letter-spacing: -0.01em; color: var(--ink); }}

/* buttons */
.stButton button, .stDownloadButton button, [data-testid="stPopover"] button {{
  border-radius: 8px; font-weight: 600; min-height: 2.6rem;
}}
button[kind="primary"], [data-testid="stBaseButton-primary"] {{
  background: var(--accent) !important; border-color: var(--accent) !important; color: #fff !important;
}}

/* selected segmented controls / pills / focused inputs: blue, not Streamlit's default red */
button[data-variant="segmented_control"][data-selected="true"], button[data-variant="pills"][data-selected="true"] {{
  background:#eaf0ff !important; border-color: var(--accent) !important; color: var(--accent) !important; font-weight:650; }}
button[data-variant="segmented_control"] {{ min-height:2.5rem; padding: 0 1rem; }}
[data-baseweb="input"]:focus-within, [data-baseweb="base-input"]:focus-within, [data-testid="stTextInputRootElement"]:focus-within,
[data-baseweb="select"] > div:focus-within {{ border-color: var(--accent) !important; }}
[data-testid="stTextInput"] input {{ font-size:1rem; }}

/* top bar */
.tb-brand {{ display:flex; align-items:center; gap:.7rem; padding-top:.35rem; }}
.tb-logo {{ width:38px; height:38px; border-radius:9px; background:var(--accent); color:#fff;
  display:flex; align-items:center; justify-content:center; font-weight:800; font-size:1.05rem; }}
.tb-title {{ font-size:1.35rem; font-weight:750; line-height:1.1; }}
.tb-sub {{ color:var(--muted); font-size:.92rem; }}
.sim-bar {{ background:#fff7e6; border:1px solid #f5d9a8; color:#7a4a00; border-radius:8px;
  padding:.45rem .8rem; font-size:.9rem; margin:.4rem 0 .2rem 0; }}
.howto {{ color:var(--muted); font-size:.98rem; margin:.2rem 0 .8rem 0; }}

/* step strip (one KPI card, Plausible-style) */
.steps {{ display:grid; grid-template-columns: repeat(4, 1fr); background:#fff; border:1px solid var(--line);
  border-radius:12px; overflow:hidden; margin: .3rem 0 1rem 0; }}
.step {{ padding: .9rem 1.1rem 1rem 1.1rem; border-right:1px solid var(--line); }}
.step:last-child {{ border-right:none; }}
.step.active {{ background:#eef3ff; box-shadow: inset 0 -3px 0 var(--accent); }}
.step .k {{ font-size:.78rem; font-weight:700; text-transform:uppercase; letter-spacing:.04em; color:var(--muted); }}
.step .n {{ display:inline-flex; width:22px; height:22px; border-radius:50%; background:var(--ink); color:#fff;
  font-size:.75rem; align-items:center; justify-content:center; margin-right:.4rem; }}
.step.active .n {{ background:var(--accent); }}
.step .v {{ font-size:1.9rem; font-weight:750; margin-top:.25rem; line-height:1.15; }}
.step .s {{ color:var(--muted); font-size:.9rem; }}

/* section titles */
.sec {{ display:flex; align-items:baseline; justify-content:space-between; margin: 1.3rem 0 .5rem 0; }}
.sec .t {{ font-size:1.35rem; font-weight:750; color:var(--ink); }}
.sec span {{ color:var(--muted); font-size:.95rem; }}

/* map placeholder */
.mapph {{ height: 340px; border-radius:12px; border:1px solid var(--line); position:relative; overflow:hidden;
  background:
    radial-gradient(circle at 30% 40%, rgba(31,79,209,.08), transparent 40%),
    radial-gradient(circle at 75% 60%, rgba(31,79,209,.06), transparent 35%),
    repeating-linear-gradient(0deg, #eef1f5 0 1px, transparent 1px 40px),
    repeating-linear-gradient(90deg, #eef1f5 0 1px, transparent 1px 40px), #fbfcfd; }}
.mapph .msg {{ position:absolute; inset:0; display:flex; flex-direction:column; align-items:center;
  justify-content:center; color:var(--muted); gap:.3rem; }}
.mapph .msg b {{ color:var(--ink); font-size:1.15rem; }}
.mapph .legend {{ position:absolute; right:14px; top:14px; background:#fff; border:1px solid var(--line);
  border-radius:10px; padding:.6rem .8rem; font-size:.88rem; line-height:1.7; }}
.dot {{ display:inline-block; width:10px; height:10px; border-radius:50%; margin-right:.45rem; vertical-align:middle; }}

/* urgent report cards (Mass511 colour bar on the left) */
[class*="st-key-card_"] {{ background:#fff; border:1px solid var(--line); border-radius:12px;
  padding: 1rem 1.1rem 1rem 1.25rem; border-left-width:7px; gap:.55rem; }}
.c-top {{ display:flex; justify-content:space-between; align-items:center; gap:.5rem; }}
.pill {{ display:inline-block; padding:.12rem .6rem; border-radius:999px; font-size:.82rem; font-weight:700; color:#fff; }}
.c-date {{ color:var(--muted); font-size:.86rem; }}
.c-bridge {{ font-size:1.5rem; font-weight:780; margin-top:.35rem; line-height:1.15; }}
.c-place {{ color:var(--muted); font-size:.95rem; margin-top:.1rem; }}
.c-bridge span {{ font-size:1.05rem; font-weight:500; color:var(--muted); margin-left:.35rem; }}
.c-head {{ font-size:1rem; margin-top:.35rem; min-height:3.1em; display:-webkit-box; -webkit-line-clamp:2;
  -webkit-box-orient:vertical; overflow:hidden; }}
.chips {{ display:flex; flex-wrap:wrap; gap:.35rem; margin-top:.55rem; }}
.chip {{ font-size:.82rem; padding:.15rem .55rem; border-radius:6px; background:#f1f3f6; color:#334155; border:1px solid #e6e9ee; }}
.chip.red {{ background:#fdecec; color:#9b1c1c; border-color:#f7caca; }}
.chip.amber {{ background:#fff4e0; color:#8a5300; border-color:#f3d9a8; }}
.chip.green {{ background:#e9f7ef; color:#166534; border-color:#bfe5cd; }}
.c-cost {{ font-size:1.05rem; font-weight:700; margin-top:.6rem; padding-bottom:1.1rem; }}
.c-cost span {{ color:var(--muted); font-weight:500; font-size:.88rem; }}

/* generic white panel */
[class*="st-key-panel_"] {{ background:#fff; border:1px solid var(--line); border-radius:12px; padding:1rem 1.2rem; }}

/* review view: the cited page stays in view while scrolling the steps */
.st-key-panel_page {{ position: sticky; top: 1rem; }}
[data-testid="stColumn"]:has(.st-key-panel_page) {{ align-self: flex-start; position: sticky; top: 1rem; }}
.rv-title {{ font-size:1.9rem; font-weight:780; line-height:1.15; }}
.rv-title span {{ font-size:1.15rem; font-weight:500; color:var(--muted); margin-left:.4rem; }}
.rv-meta {{ color:var(--muted); margin-top:.2rem; }}
.stepnum {{ display:flex; align-items:center; gap:.6rem; font-size:1.15rem; font-weight:750; margin:.1rem 0 .4rem 0; }}
.stepnum i {{ font-style:normal; width:28px; height:28px; border-radius:50%; background:var(--accent); color:#fff;
  display:flex; align-items:center; justify-content:center; font-size:.9rem; }}
.quote {{ border-left:4px solid var(--accent); background:#f6f8fc; padding:.7rem .9rem; border-radius:6px;
  font-size:1.05rem; }}
.src {{ color:var(--muted); font-size:.88rem; margin-top:.35rem; }}
.conf {{ border:1px solid #f3c5c5; background:#fff6f6; border-radius:10px; padding:.7rem .9rem; margin-bottom:.5rem; }}
.conf.warn {{ border-color:#f1d9a6; background:#fffaf0; }}
.conf.info {{ border-color:#d7e0ef; background:#f7f9fd; }}
.conf b {{ display:block; margin-bottom:.15rem; }}
.conf .src {{ margin-top:.25rem; }}
.big-cost {{ font-size:2.1rem; font-weight:780; line-height:1.1; }}
.tag {{ display:inline-block; font-size:.72rem; font-weight:700; letter-spacing:.03em; padding:.05rem .4rem;
  border-radius:4px; color:#fff; vertical-align:middle; }}
.signed {{ border:1px solid #bfe5cd; background:#eefaf2; color:#14532d; border-radius:10px; padding:.7rem .9rem; }}
.signed.rej {{ border-color:#f3c5c5; background:#fff6f6; color:#7f1d1d; }}

/* cost bars (work orders page) */
.bar {{ height:12px; border-radius:6px; background:#e8edf7; overflow:hidden; }}
.bar i {{ display:block; height:100%; background:var(--accent); border-radius:6px; }}
.barrow {{ display:grid; grid-template-columns: 160px 1fr 190px; gap:.8rem; align-items:center; margin:.35rem 0; font-size:.95rem; }}
</style>
"""


def inject() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def esc(s) -> str:
    return html.escape("" if s is None else str(s))


def tag(label: str) -> str:
    """Small coloured PUBLIC / DERIVED / SIMULATED tag."""
    return f'<span class="tag" style="background:{LABEL_COLOR.get(label, "#64748b")}">{esc(label)}</span>'


def urgency_pill(u: str | None) -> str:
    return f'<span class="pill" style="background:{URGENCY_COLOR[u]}">{esc(u or "Urgency not stated")}</span>'


def card_bar_css(key: str, urgency: str | None) -> str:
    return f"<style>.st-key-{key}{{border-left-color:{URGENCY_COLOR[urgency]} !important;}}</style>"
