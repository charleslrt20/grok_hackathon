"""Render a report page with the cited quote highlighted, for the item detail view."""

from functools import lru_cache

import pymupdf

from triage.paths import safe_path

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
