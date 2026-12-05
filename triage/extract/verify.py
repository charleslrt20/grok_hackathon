"""Check that a quote Grok cites actually appears on the page it names."""


_QUOTES = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'", "‐": "", "–": "", "—": "", "-": "", "•": ""})

# Long quotes are matched on their start only: Grok sometimes trims or rewords the tail.
MATCH_CHARS = 80


def normalize(s: str) -> str:
    """Lowercase, straighten quotes, drop hyphens and bullets, collapse whitespace."""
    return " ".join(s.translate(_QUOTES).lower().split())


def verify_quote(quote: str, pages: list[str], page: int) -> tuple[bool, int]:
    """(True, page) if the quote is on the cited 1-based page; (True, other) if found elsewhere;
    else (False, page)."""
    needle = normalize(quote)[:MATCH_CHARS]
    if not needle:
        return False, page
    if 1 <= page <= len(pages) and needle in normalize(pages[page - 1]):
        return True, page
    for n, text in enumerate(pages, start=1):
        if needle in normalize(text):
            return True, n
    return False, page
