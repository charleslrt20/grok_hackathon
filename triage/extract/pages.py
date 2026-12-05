"""Page text and page images from a report PDF.

Pages are numbered from 1 everywhere outside this module (citations, UI, prompts);
`page_texts()` returns a list where index 0 is page 1.
"""

from functools import lru_cache
from pathlib import Path

import pymupdf

from triage.paths import safe_path

# Below this much text in the whole file, treat it as an image-only scan (needs Grok vision).
SCANNED_MAX_CHARS = 50


@lru_cache(maxsize=256)
def _page_texts(resolved: Path) -> tuple[str, ...]:
    with pymupdf.open(resolved) as doc:
        return tuple(page.get_text() for page in doc)


def page_texts(path: Path) -> list[str]:
    """Text of every page, index 0 = page 1. Empty strings for pages with no text layer."""
    return list(_page_texts(safe_path(path)))


def page_png(path: Path, page: int, zoom: float = 2.0) -> bytes:
    """PNG of one page (1-based). zoom 2.0 is about 144 dpi, enough for Grok vision and the viewer."""
    with pymupdf.open(safe_path(path)) as doc:
        if not 1 <= page <= doc.page_count:
            raise ValueError(f"page {page} out of range 1..{doc.page_count} for {Path(path).name}")
        pix = doc[page - 1].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
        return pix.tobytes("png")


def is_scanned(path: Path) -> bool:
    """True when the PDF has (almost) no text layer, so text extraction alone gets nothing."""
    return sum(len(t.strip()) for t in page_texts(path)) < SCANNED_MAX_CHARS
