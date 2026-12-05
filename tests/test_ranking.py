from tests.fixtures import DRAFT, FINDING, FLAG
from triage.ranking import rank


def _draft(item_id: str, urgency, severity="Moderate", flags=None):
    f = FINDING.model_copy(update={"finding_id": item_id, "urgency": urgency, "severity": severity})
    return DRAFT.model_copy(update={"item_id": item_id, "finding": f, "flags": flags or []})


def test_rank_none_urgency_last():
    drafts = [_draft("none", None, "Critical"), _draft("sched", "Schedule", "Minor"),
              _draft("imm", "Immediate"), _draft("asap", "ASAP")]
    order = [d.item_id for d in rank(drafts)]
    assert order == ["imm", "asap", "sched", "none"]
    assert rank(drafts)[-1].rank_reasons[0] == "no urgency stated"


def test_conflict_breaks_tie_within_urgency():
    plain = _draft("plain", "ASAP", "Critical")
    conflicted = _draft("conflict", "ASAP", "Moderate", flags=[FLAG])
    order = [d.item_id for d in rank([plain, conflicted])]
    assert order == ["conflict", "plain"]


def test_report_level_conflict_counts():
    plain = _draft("plain", "ASAP", "Critical")
    other = _draft("other", "ASAP", "Moderate")
    other = other.model_copy(update={"finding": other.finding.model_copy(update={"report_id": "R2"})})
    flag = FLAG.model_copy(update={"report_id": "R2"})
    assert [d.item_id for d in rank([plain, other], report_flags=[flag])] == ["other", "plain"]


def test_severity_then_reasons():
    out = rank([_draft("mod", "ASAP", "Moderate"), _draft("sev", "ASAP", "Severe", flags=[FLAG])])
    assert out[0].item_id == "sev"
    reasons = out[0].rank_reasons
    assert reasons[:3] == ["ASAP", "conflicts with inventory", "Severe"]


def test_rank_reasons_include_rating_and_adt_when_data_present():
    from tests.conftest import _BRIDGES_CSV

    if not _BRIDGES_CSV.exists():
        return
    reasons = rank([_draft("a", "ASAP")])[0].rank_reasons
    assert "lowest rating 5" in reasons and "ADT 3,100" in reasons


def test_more_kinds_of_conflict_rank_higher():
    prior = FLAG.model_copy(update={"check": "prior", "message": "Dropped from 6 to 4."})
    one = _draft("one", "ASAP", "Critical", flags=[FLAG])
    two = _draft("two", "ASAP", "Moderate", flags=[FLAG, prior])
    out = rank([one, two])
    assert [d.item_id for d in out] == ["two", "one"]
    assert out[0].rank_reasons[1:3] == ["conflicts with inventory", "conflicts with previous report"]
