"""Source previews: the cited part of the document, highlighted, under every unfolded 'Source'.

preview() returns HTML for inside a fold_sources() block: a band of the PDF page around the quote
with the quote marked, or the cited CSV row, plus "Open full document" and "Download" links.
"Open full document" opens this app in a new tab with ?doc=..., where viewer_page() shows every page
(cited page first, highlighted) and offers the original and a highlighted copy for download.
"""

import base64
from functools import lru_cache
from urllib.parse import urlencode

import pandas as pd
import pymupdf
import streamlit as st

from triage.paths import safe_path
from triage.viewer import highlighted_pdf, locate_quote
from ui.theme import esc, tag

BAND_PT = 230  # height of the preview band, in PDF points (a page is 792)
MAX_VIEW_PAGES = 40


def _label(rel_file: str) -> str:
    for lab in ("SIMULATED", "DERIVED", "PUBLIC"):
        if lab in rel_file:
            return lab
    return ""


def _norm(file: str) -> str:
    """Citations hold paths relative to data/ ('bridges/...'); some row sources hold only a file name."""
    return file if "/" in file else f"bridges/{file}"


def viewer_href(file: str, page: int | None = None, quote: str = "", row: str | None = None) -> str:
    q = {"doc": _norm(file)}
    if page:
        q["page"] = page
    if quote:
        q["q"] = quote[:300]
    if row:
        q["row"] = row
    return "?" + urlencode(q)


@lru_cache(maxsize=256)
def _img_src(rel: str, page: int) -> str:
    """The page image inlined as a JPEG data URI: works on any server, with or without static serving."""
    src = safe_path(rel)
    with pymupdf.open(src) as doc:
        pix = doc[page - 1].get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5))
        return "data:image/jpeg;base64," + base64.b64encode(pix.tobytes("jpeg", jpg_quality=75)).decode()


def _page_html(rel: str, page: int, quote: str, band: bool) -> str:
    """One page as an image with the quote boxes drawn over it. band=True crops to the quote."""
    loc = locate_quote(rel, page, quote)
    w, h, boxes = loc["w"], loc["h"], loc["boxes"]
    marks = "".join(
        f'<span class="dp-hl" style="left:{x0 / w * 100:.2f}%;top:{y0 / h * 100:.2f}%;'
        f'width:{(x1 - x0) / w * 100:.2f}%;height:{(y1 - y0) / h * 100:.2f}%"></span>'
        for x0, y0, x1, y1 in boxes)
    alt = f"Page {page} of {rel.rsplit('/', 1)[-1]}"
    img = f'<div class="dp-page"><img src="{_img_src(rel, page)}" alt="{esc(alt)}" loading="lazy">{marks}</div>'
    if not band:
        return img
    if boxes:
        y0, y1 = min(b[1] for b in boxes), max(b[3] for b in boxes)
        size = min(h, max(BAND_PT, y1 - y0 + 120))
        top = min(max(0.0, (y0 + y1) / 2 - size / 2), h - size)
    else:
        size, top = min(h, BAND_PT + 100), 0.0
    return (f'<div class="dp-band" style="aspect-ratio:{w:.0f}/{size:.0f}">'
            f'<div style="margin-top:-{top / w * 100:.2f}%">{img}</div></div>')


def _note(loc: dict, quote: str) -> str:
    if not quote:
        return ""
    if loc["boxes"]:
        return '<span class="dp-note">Cited words highlighted</span>'
    if not loc["has_text"]:
        return '<span class="dp-note">Scanned page with no text layer: read it by eye, words can\'t be highlighted</span>'
    return '<span class="dp-note">Exact words not found on this page: showing its top</span>'


@lru_cache(maxsize=16)
def _table(path: str, mtime: float) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def _row_filter(row: str) -> list[tuple[str, str]]:
    """'WORK_ORDER_ID=WO-1' or 'source_pdf=x.pdf, item_no=3' -> exact column=value pairs (others ignored)."""
    pairs = []
    for part in row.split(", "):
        k, sep, v = part.partition("=")
        if sep and k.strip().replace("_", "").isalnum() and "*" not in v and not k.endswith(("<", ">")):
            pairs.append((k.strip(), v.strip()))
    return pairs


def _matching_rows(rel: str, row: str) -> pd.DataFrame | None:
    path = safe_path(rel)
    pairs = _row_filter(row or "")
    if path.suffix.lower() != ".csv" or not pairs or path.stat().st_size > 20_000_000:
        return None
    df = _table(str(path), path.stat().st_mtime)
    if any(k not in df.columns for k, _ in pairs):
        return None
    m = df
    for k, v in pairs:
        m = m[m[k] == v]
    return m


def _row_html(m: pd.DataFrame, keys: set[str]) -> str:
    rec = m.iloc[0]
    cols = [c for c in m.columns if c in keys] + [c for c in m.columns if c not in keys and rec[c] != ""][:10]
    rows = "".join(f'<tr class="{"dp-key" if c in keys else ""}"><th>{esc(c)}</th><td>{esc(rec[c])}</td></tr>'
                   for c in cols)
    more = f' <span class="dp-note">· first of {len(m)} matching rows</span>' if len(m) > 1 else ""
    return f'<table class="dp-row">{rows}</table>{more}'


def preview(file: str | None, page: int | None = None, quote: str = "", row: str | None = None) -> str:
    """HTML preview of a cited source, for inside fold_sources(). Empty if the file isn't on this machine."""
    if not file:
        return ""
    rel = _norm(file)
    try:
        path = safe_path(rel)
        if not path.is_file():
            return ""
        body, note = "", ""
        if path.suffix.lower() == ".pdf" and page:
            body = _page_html(rel, page, quote, band=True)
            note = _note(locate_quote(rel, page, quote), quote)
        elif row:
            m = _matching_rows(rel, row)
            if m is not None and len(m):
                body = _row_html(m, {k for k, _ in _row_filter(row)})
        kind = "document" if path.suffix.lower() == ".pdf" else "file"
        bar = (f'<div class="dp-bar"><a class="dp-btn primary" href="{viewer_href(rel, page, quote, row)}" '
               f'target="_blank" rel="noopener">Open full {kind} &amp; download ↗</a>{note}</div>')
        return f'<div class="dp">{body}{bar}</div>'
    except Exception:  # noqa: BLE001 - a preview that fails must never break the page around it
        return ""


def source_line(inner_html: str, preview_html: str) -> str:
    """A source line that opens its preview only when clicked (the preview is hidden until then)."""
    if not preview_html:
        return f'<div class="src">{inner_html}</div>'
    return (f'<details class="srcitem"><summary class="src">{inner_html}'
            f'<span class="dp-cue">Show in document</span></summary>{preview_html}</details>')


# -- full viewer (new tab) ------------------------------------------------------------------------

def wanted() -> bool:
    return "doc" in st.query_params


def viewer_page() -> None:
    """The whole document in its own tab: cited page first with the quote highlighted, then every page."""
    qp = st.query_params
    rel, quote, row = qp.get("doc", ""), qp.get("q", ""), qp.get("row", "")
    try:
        page = int(qp.get("page", "0") or 0)
    except ValueError:
        page = 0
    try:
        path = safe_path(rel)
        if not path.is_file():
            raise FileNotFoundError(rel)
    except (ValueError, FileNotFoundError):
        st.error("This document isn't available on this machine.")
        return
    label = _label(rel)
    st.markdown(f'<div class="rv-title">{esc(path.name)}</div>'
                f'<div class="rv-meta">{tag(label) if label else ""} {esc(rel)}'
                f'{f" · cited on page {page}" if page else ""}{f" · {esc(row)}" if row else ""}</div>',
                unsafe_allow_html=True)
    if label == "SIMULATED":
        st.warning("SIMULATED document: synthetic hackathon data, not a real bridge condition.")
    if quote:
        st.markdown(f'<div class="quote">“{esc(quote)}”</div>', unsafe_allow_html=True)

    if path.suffix.lower() == ".pdf":
        _pdf_view(rel, path, page, quote)
    else:
        _file_view(rel, path, row)
    st.caption("Opened in a new tab. Close it to return to the app. The files in data/ are never changed.")


def _pdf_view(rel: str, path, page: int, quote: str) -> None:
    n = locate_quote(rel, 1, "")["pages"]
    page = page if 1 <= page <= n else 0
    loc = locate_quote(rel, page, quote) if page else None
    a, b = st.columns(2)
    a.download_button("Download original PDF", path.read_bytes(), path.name, "application/pdf", width="stretch")
    if page and quote:
        _, data, boxes = highlighted_pdf(rel, page, quote)
        b.download_button("Download with the quote highlighted", data, f"{path.stem}_highlighted.pdf",
                          "application/pdf", width="stretch", disabled=not boxes)
    if page:
        st.markdown(f"**Cited page {page} of {n}** · {_note(loc, quote) or ''}", unsafe_allow_html=True)
        st.markdown(f'<div class="dp-full">{_page_html(rel, page, quote, band=False)}</div>', unsafe_allow_html=True)
    st.markdown(f"**The whole document · {n} page{'s' if n != 1 else ''}**")
    for p in range(1, min(n, MAX_VIEW_PAGES) + 1):
        cls = "dp-full dp-cited" if p == page else "dp-full"
        st.markdown(f'<div class="dp-pno">Page {p}{" · cited" if p == page else ""}</div>'
                    f'<div class="{cls}">{_page_html(rel, p, quote if p == page else "", band=False)}</div>',
                    unsafe_allow_html=True)
    if n > MAX_VIEW_PAGES:
        st.caption(f"Showing the first {MAX_VIEW_PAGES} pages. Download the PDF to read the rest.")


def _file_view(rel: str, path, row: str) -> None:
    st.download_button(f"Download {path.name}", path.read_bytes(), path.name, width="content")
    if path.suffix.lower() != ".csv":
        if path.suffix.lower() in (".md", ".txt") and path.stat().st_size < 2_000_000:
            st.markdown(path.read_text(errors="replace"))
        return
    if path.stat().st_size > 20_000_000:
        st.caption("This file is too large to show here. Download it to read it.")
        return
    df = _table(str(path), path.stat().st_mtime)
    m = _matching_rows(rel, row) if row else None
    if m is not None and len(m):
        st.markdown(f"**The cited row{'s' if len(m) > 1 else ''}**")
        st.dataframe(m, hide_index=True, width="stretch")
    st.markdown(f"**The whole file · {len(df):,} rows**")
    st.dataframe(df, hide_index=True, width="stretch", height=520)
