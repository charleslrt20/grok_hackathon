from datetime import date

import pytest

from tests.conftest import needs_data
from tests.fixtures import CITATION, FINDING, REPORT
from triage.paths import BRIDGES_DIR

DOCS = BRIDGES_DIR / "docs"
CURRENT = DOCS / "SIMULATED_inspection_reports"
PRIOR = DOCS / "SIMULATED_inspection_reports_prior"
SPECIAL = CURRENT / "B-16-117_3HF_Boston_special_2023-12-03.pdf"
ROUTINE = CURRENT / "B-16-117_3HF_Boston_routine_2023-10-15.pdf"


def _finding(n=1, **kw):
    base = FINDING.model_dump()
    base.update(finding_id=f"{REPORT.report_id}#{n}", **kw)
    return FINDING.model_validate(base)


def _report(**kw):
    base = REPORT.model_dump()
    base.update(kw)
    return REPORT.model_validate(base)


@pytest.fixture(scope="module")
def special():
    from triage.extract.simparse import parse_simulated

    return parse_simulated(SPECIAL)


@pytest.fixture(scope="module")
def routine():
    from triage.extract.simparse import parse_simulated

    return parse_simulated(ROUTINE)


# ---------- B1: identity ----------


@needs_data
def test_identity_clean_for_b16117(special):
    from triage.checks import check_identity

    assert check_identity(special) == []


@needs_data
def test_identity_unknown_bin_is_conflict():
    from triage.checks import check_identity

    flags = check_identity(_report(bin="XXX"))
    conflicts = [f for f in flags if f.level == "conflict"]
    assert len(conflicts) == 1
    assert "not in inventory" in conflicts[0].message
    assert len(conflicts[0].sources) == 2


@needs_data
def test_identity_printed_number_mismatch_is_conflict():
    from triage.checks import check_identity

    flags = check_identity(_report(structure_number_printed="B161173HFDOT999"))
    assert [(f.check, f.level) for f in flags] == [("identity", "conflict")]
    assert flags[0].sources[1].row == "STRUCTURE_NUMBER_008=B161173HFDOT634"


@needs_data
def test_identity_town_mismatch_is_warning():
    from triage.checks import check_identity

    flags = check_identity(_report(town="Cambridge"))
    assert [(f.check, f.level) for f in flags] == [("identity", "warning")]


@needs_data
def test_identity_filename_mismatch_is_warning():
    from triage.checks import check_identity

    flags = check_identity(_report(report_id="B-16-118_3HF_Boston_special_2023-12-03"))
    assert [(f.check, f.level) for f in flags] == [("identity", "warning")]
    assert "File name" in flags[0].message


def test_identity_missing_bin_is_warning_without_data_lookup():
    from triage.checks import check_identity

    flags = check_identity(_report(bin=None))
    assert [(f.check, f.level) for f in flags] == [("identity", "warning")]


# ---------- B1: inventory ----------


@needs_data
def test_inventory_special_conflict_on_item_60(special):
    from triage.checks import check_inventory

    flags = check_inventory(special)
    assert len(flags) == 1
    f = flags[0]
    assert (f.check, f.level) == ("inventory", "conflict")
    assert "item 60" in f.message and "rated 4" in f.message and "6 in the NBI" in f.message
    assert len(f.sources) == 2
    assert f.sources[0].file == special.file and f.sources[0].page == 1
    assert f.sources[1].file == "bridges/DERIVED_rating_history.csv"
    assert f.sources[1].row == "NBI_YEAR=2023"


@needs_data
def test_inventory_routine_no_flag(routine):
    from triage.checks import check_inventory

    assert check_inventory(routine) == []


@needs_data
def test_inventory_n_ratings_no_flag_no_crash():
    from triage.checks import check_inventory

    # NBI has culvert "N" for B-16-117; report-side None for every other item.
    r = _report(ratings={"58": None, "59": None, "60": None, "61": None, "62": 3})
    assert check_inventory(r) == []


@needs_data
def test_inventory_one_side_poor_is_conflict_even_if_diff_is_1():
    from triage.checks import check_inventory

    # NBI 2023 deck is 5; a report deck of 4 crosses into Poor.
    r = _report(ratings={"58": 4, "59": 5, "60": 6, "61": None, "62": None})
    flags = check_inventory(r)
    assert len(flags) == 1 and "item 58" in flags[0].message


def test_inventory_no_date_no_flag():
    from triage.checks import check_inventory

    assert check_inventory(_report(inspection_date=None)) == []


# ---------- B2: self ----------


def test_self_minor_immediate_warns():
    from triage.checks import check_self

    r = _report(findings=[_finding(severity="Minor", urgency="Immediate")], ratings={})
    flags = check_self(r)
    assert len(flags) == 1
    assert (flags[0].check, flags[0].level) == ("self", "warning")
    assert "Minor severity but Immediate urgency" in flags[0].message
    assert flags[0].finding_id == r.findings[0].finding_id


def test_self_critical_schedule_warns():
    from triage.checks import check_self

    r = _report(findings=[_finding(severity="Critical", urgency="Schedule")], ratings={})
    assert len(check_self(r)) == 1


def test_self_moderate_prioritize_ok():
    from triage.checks import check_self

    r = _report(findings=[_finding(severity="Moderate", urgency="Prioritize")], ratings={})
    assert check_self(r) == []


def test_self_none_urgency_no_crash():
    from triage.checks import check_self

    r = _report(findings=[_finding(severity="Minor", urgency=None)], ratings={})
    assert check_self(r) == []


def test_self_poor_rating_without_serious_finding_warns():
    from triage.checks import check_self

    r = _report(findings=[_finding(severity="Minor", urgency="Schedule")])  # SUB rated 4
    flags = check_self(r)
    assert len(flags) == 1 and "Substructure is rated 4" in flags[0].message


def test_self_fixture_report_clean():
    from triage.checks import check_self

    assert check_self(REPORT) == []  # SUB rated 4 with a Severe pier finding


# ---------- B2: rules ----------


@needs_data
def test_rules_special_conflict_cites_page_73(special):
    from triage.checks import CODING_GUIDE_QUOTE, check_rules

    flags = check_rules(special)
    conflicts = [f for f in flags if f.level == "conflict"]
    assert len(conflicts) == 1
    report_src, guide_src = conflicts[0].sources
    assert report_src.file == special.file and report_src.page == 2
    assert guide_src.file.endswith("fhwa_nbi_coding_guide_1995.pdf")
    assert guide_src.page == 73 and guide_src.quote == CODING_GUIDE_QUOTE
    infos = [f for f in flags if f.level == "info"]
    assert len(infos) == 1 and "Poor bridges" in infos[0].message


@needs_data
def test_rules_guide_quote_is_on_page_73():
    from triage.checks import CODING_GUIDE_FILE, CODING_GUIDE_PAGE, CODING_GUIDE_QUOTE
    from triage.extract.pages import page_texts

    text = " ".join(page_texts(CODING_GUIDE_FILE)[CODING_GUIDE_PAGE - 1].split())
    assert CODING_GUIDE_QUOTE in text


def test_rules_short_interval_no_flag():
    from triage.checks import check_rules

    assert check_rules(_report(recommended_freq_months=12)) == []


def test_rules_no_poor_rating_no_flag():
    from triage.checks import check_rules

    assert check_rules(_report(ratings={"58": 5, "59": 5, "60": 5, "61": None, "62": None})) == []


def test_rules_unknown_interval_no_flag():
    from triage.checks import check_rules

    assert check_rules(_report(recommended_freq_months=None)) == []


# ---------- B2: quotes ----------


def test_quotes_unverified_warns():
    from triage.checks import check_quotes

    cite = CITATION.model_copy(update={"verified": False})
    r = _report(findings=[_finding(citation=cite)])
    flags = check_quotes(r)
    assert len(flags) == 1
    assert (flags[0].check, flags[0].level) == ("quote", "warning")
    assert flags[0].finding_id == r.findings[0].finding_id


def test_quotes_verified_or_unknown_ok():
    from triage.checks import check_quotes

    unknown = CITATION.model_copy(update={"verified": None})
    r = _report(findings=[_finding(1), _finding(2, citation=unknown)])
    assert check_quotes(r) == []


# ---------- B3: previous report ----------


def test_find_previous_none_for_single_report():
    from triage.checks import find_previous

    assert find_previous(REPORT, [REPORT]) is None


def test_find_previous_latest_strictly_earlier():
    from triage.checks import find_previous

    old = _report(report_id="old", inspection_date=date(2021, 1, 1))
    mid = _report(report_id="mid", inspection_date=date(2023, 10, 15))
    later = _report(report_id="later", inspection_date=date(2024, 1, 1))
    same_day = _report(report_id="same", inspection_date=REPORT.inspection_date)
    other = _report(report_id="other", bin="ZZZ", inspection_date=date(2023, 11, 1))
    assert find_previous(REPORT, [old, mid, later, same_day, other, REPORT]).report_id == "mid"


def test_prior_none_is_empty():
    from triage.checks import check_prior

    assert check_prior(REPORT, None) == []


def test_prior_big_drop_after_long_gap_is_info_only():
    from triage.checks import check_prior

    prev = _report(report_id="prev", inspection_date=date(2021, 12, 3),
                   ratings={"58": 5, "59": 5, "60": 7, "61": None, "62": None})
    flags = check_prior(REPORT, prev)
    assert [(f.check, f.level) for f in flags] == [("prior", "info")]
    assert "dropped from 7 to 4" in flags[0].message


@needs_data
def test_b16117_special_vs_routine(special, routine):
    from triage.checks import check_prior, find_previous

    prev = find_previous(special, [special, routine])
    assert prev.report_id == routine.report_id
    flags = check_prior(special, prev)
    conflicts = [f for f in flags if f.level == "conflict"]
    assert len(conflicts) == 1
    c = conflicts[0]
    assert "item 60" in c.message and "6 to 4" in c.message and "49 days" in c.message
    assert {s.file for s in c.sources} == {special.file, routine.file}
    assert any(f.level == "warning" and "worse since" in f.message for f in flags)
    # A special inspection covers selected elements only: nothing "disappears".
    assert not any("disappeared" in f.message for f in flags)


@needs_data
def test_prior_pair_from_prior_folder_reports_change():
    from triage.checks import check_prior, find_previous
    from triage.extract.simparse import parse_simulated

    cur = parse_simulated(CURRENT / "B-16-061_4RM_Boston_routine_2024-03-20.pdf")
    prev = parse_simulated(next(PRIOR.glob("B-16-061_4RM_*.pdf")))
    assert find_previous(cur, [cur, prev]).report_id == prev.report_id
    flags = check_prior(cur, prev)
    assert any(
        ("worse since" in f.message) or ("new since" in f.message) or ("disappeared" in f.message)
        for f in flags
    )


@needs_data
def test_prior_disappeared_without_repair_cites_work_orders():
    from triage.checks import check_prior

    # Routine report on B-16-117 drops a deck finding; no closed work order in between.
    deck = _finding(2, component="DECK", element="Wearing surface", severity="Moderate", urgency="Prioritize")
    prev = _report(report_id="prev", kind="routine", inspection_date=date(2023, 10, 15),
                   findings=[FINDING, deck])
    cur = _report(kind="routine")
    gone = [f for f in check_prior(cur, prev) if "disappeared" in f.message]
    assert len(gone) == 1 and gone[0].level == "warning"
    assert gone[0].sources[1].file == "bridges/SIMULATED_work_orders.csv"


# ---------- B4: work orders ----------


def _wo_case(status: str):
    from triage.data import load_work_orders

    wo = load_work_orders()
    row = wo[(wo["WORK_TYPE"] == "Reseal deck joint") & (wo["STATUS"] == status)].iloc[0]
    others = wo[(wo["STRUCTURE_NUMBER_008"] == row["STRUCTURE_NUMBER_008"])
                & (wo["WORK_TYPE"] == "Reseal deck joint")
                & (wo["STATUS"].isin(["Open", "Scheduled", "Deferred - winter"]))]
    return row["STRUCTURE_NUMBER_008"], row["WORK_ORDER_ID"], set(others["WORK_ORDER_ID"])


@needs_data
def test_work_orders_open_joint_is_covered():
    from triage.checks import check_work_orders

    sn, wo_id, active = _wo_case("Open")
    f = _finding(component="DECK", element="Joints", urgency="Schedule", severity="Moderate")
    flags, covered = check_work_orders(f, sn, "Reseal deck joint")
    assert wo_id in covered and set(covered) == active
    assert flags[0].level == "info" and wo_id in flags[0].message
    assert f"WORK_ORDER_ID={wo_id}" in [s.row for s in flags[0].sources]


@needs_data
def test_work_orders_urgent_on_deferred_warns():
    from triage.checks import check_work_orders

    sn, wo_id, _ = _wo_case("Deferred - winter")
    f = _finding(component="DECK", element="Joints", urgency="ASAP", severity="Severe")
    flags, covered = check_work_orders(f, sn, "Reseal deck joint")
    assert wo_id in covered
    warns = [x for x in flags if x.level == "warning"]
    assert len(warns) == 1 and "winter-deferred" in warns[0].message


@needs_data
def test_work_orders_deferred_not_urgent_no_warning():
    from triage.checks import check_work_orders

    sn, _, _ = _wo_case("Deferred - winter")
    f = _finding(component="DECK", element="Joints", urgency="Schedule", severity="Minor")
    flags, _ = check_work_orders(f, sn, "Reseal deck joint")
    assert [x.level for x in flags] == ["info"]


@needs_data
def test_work_orders_other_type_not_covered():
    from triage.checks import check_work_orders

    sn, _, _ = _wo_case("Open")
    flags, covered = check_work_orders(FINDING, sn, "Engineer review needed")
    assert flags == [] and covered == []


# ---------- all report checks ----------


@needs_data
def test_run_report_checks_special(special, routine):
    from triage.checks import run_report_checks

    flags = run_report_checks(special, [special, routine])
    conflicts = {(f.check, f.level) for f in flags if f.level == "conflict"}
    assert conflicts == {("inventory", "conflict"), ("rules", "conflict"), ("prior", "conflict")}
    assert all(len(f.sources) >= 2 for f in flags if f.level == "conflict")
