"""Render a report page with the cited quote highlighted, for the item detail view and source previews."""

import hashlib
import os
import shutil
from functools import lru_cache

import pymupdf

from triage.paths import REPO_DIR, safe_path

QUOTE_PREFIX = 60  # search on the first 60 characters: long quotes wrap across lines


def _search_keys(quote: str) -> list[str]:
    q = " ".join(quote.split())
    keys = [q[:QUOTE_PREFIX], q[:30]]
    first_clause = q.split(";")[0].split(".")[0].strip()
    if len(first_clause) >= 12:
        keys.append(first_clause[:QUOTE_PREFIX])
    return [k for i, k in enumerate(keys) if k and k not in keys[:i]]


@lru_cache(maxsize=128)
def highlight_page(rel_file: str, page: int, quote: str, zoom: float = 2.0) -> tuple[bytes, int]:
    """PNG of one page (1-based) with the quote highlighted, and the number of boxes highlighted.

    0 boxes means the quote was not found on that page; the page is still returned so the
    engineer can read it. Annotations live only in memory; the PDF on disk is not changed.
    """
    with pymupdf.open(safe_path(rel_file)) as doc:
        if not 1 <= page <= doc.page_count:
            raise ValueError(f"page {page} out of range 1..{doc.page_count}")
        pg = doc[page - 1]
        hits = []
        for key in _search_keys(quote or ""):
            hits = pg.search_for(key)
            if hits:
                break
        for rect in hits:
            pg.add_highlight_annot(rect)
        pix = pg.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), annots=True)
        return pix.tobytes("png"), len(hits)


def highlighted_page_png(rel_file: str, page: int, quote: str) -> bytes:
    """PNG of the page with the quote highlighted (zoom 2)."""
    return highlight_page(rel_file, page, quote)[0]


# -- source previews ----------------------------------------------------------------------------
# Page images and highlighted copies are cached under static/docs/ (gitignored) and served by
# Streamlit's static file serving (server.enableStaticServing), so a page full of sources only
# sends links, and each page is rendered once. The PDFs in data/ are never changed.

STATIC_DIR = REPO_DIR / "static"
CACHE_DIR = STATIC_DIR / "docs"
PREVIEW_ZOOM = 1.6


def _key(*parts) -> str:
    return hashlib.sha1("\x1f".join(str(p) for p in parts).encode()).hexdigest()[:20]


def static_url(path) -> str:
    """URL of a file under static/, relative to the app page."""
    return "app/static/" + path.resolve().relative_to(STATIC_DIR.resolve()).as_posix()


@lru_cache(maxsize=2048)
def locate_quote(rel_file: str, page: int, quote: str) -> dict:
    """Where the quote sits on a page (1-based): page size in points, the hit boxes, and whether the
    page has a text layer (scanned pages don't, so nothing can be highlighted on them)."""
    with pymupdf.open(safe_path(rel_file)) as doc:
        if not 1 <= page <= doc.page_count:
            raise ValueError(f"page {page} out of range 1..{doc.page_count}")
        pg = doc[page - 1]
        hits = []
        for key in _search_keys(quote or ""):
            hits = pg.search_for(key)
            if hits:
                break
        return {"w": pg.rect.width, "h": pg.rect.height, "pages": doc.page_count,
                "boxes": [(r.x0, r.y0, r.x1, r.y1) for r in hits], "has_text": bool(pg.get_text().strip())}


def page_png(rel_file: str, page: int) -> str:
    """Static URL of a plain PNG of one page, rendered once and kept in the cache."""
    src = safe_path(rel_file)
    out = CACHE_DIR / "pages" / f"{_key(src, src.stat().st_mtime, page, PREVIEW_ZOOM)}.png"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        with pymupdf.open(src) as doc:
            pix = doc[page - 1].get_pixmap(matrix=pymupdf.Matrix(PREVIEW_ZOOM, PREVIEW_ZOOM))
            tmp = out.with_suffix(".tmp")
            tmp.write_bytes(pix.tobytes("png"))
            tmp.replace(out)
    return static_url(out)


def original_url(rel_file: str) -> str:
    """Static URL of the original file (a hard link into the cache; a copy if linking fails)."""
    src = safe_path(rel_file)
    out = CACHE_DIR / "files" / _key(src, src.stat().st_mtime) / src.name
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(src, out)
        except OSError:
            shutil.copy2(src, out)
    return static_url(out)


def highlighted_pdf(rel_file: str, page: int, quote: str) -> tuple[str, bytes, int]:
    """A copy of the whole PDF with the quote highlighted on the cited page: static URL, bytes, boxes."""
    src = safe_path(rel_file)
    out = CACHE_DIR / "marked" / _key(src, src.stat().st_mtime, page, quote) / f"{src.stem}_highlighted.pdf"
    with pymupdf.open(src) as doc:
        boxes = 0
        if 1 <= page <= doc.page_count and quote:
            pg = doc[page - 1]
            for key in _search_keys(quote):
                hits = pg.search_for(key)
                if hits:
                    for rect in hits:
                        pg.add_highlight_annot(rect)
                    boxes = len(hits)
                    break
        if not out.exists():
            out.parent.mkdir(parents=True, exist_ok=True)
            doc.save(out)
    return static_url(out), out.read_bytes(), boxes
