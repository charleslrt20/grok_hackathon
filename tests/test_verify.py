from triage.extract.verify import normalize, verify_quote

PAGES = [
    "DEFICIENCY SUMMARY\nPier 1 cap: large spall with exposed and section-lost rebar; bearing seat\ncracked. Not consistent with routine report rating.",
    "REMARKS\nDECK: The deck is a reinforced concrete deck with a bituminous wearing surface.",
]


def test_normalize():
    assert normalize("  Section-Lost\n“rebar” •  ok ") == 'sectionlost "rebar" ok'


def test_verify_quote_across_line_breaks():
    assert verify_quote("bearing seat cracked. Not consistent", PAGES, 1) == (True, 1)


def test_verify_quote_wrong_page_corrected():
    assert verify_quote("bituminous wearing surface", PAGES, 1) == (True, 2)


def test_verify_quote_out_of_range_page_searches_all():
    assert verify_quote("bituminous wearing surface", PAGES, 9) == (True, 2)


def test_verify_quote_missing():
    assert verify_quote("deck has a full-depth hole", PAGES, 1) == (False, 1)


def test_verify_quote_empty_is_unverified():
    assert verify_quote("   ", PAGES, 1) == (False, 1)


def test_verify_quote_uses_first_80_chars():
    long_quote = PAGES[0].split("\n", 1)[1][:90] + " and then words the model made up"
    assert verify_quote(long_quote, PAGES, 1) == (True, 1)
