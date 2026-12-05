import json

from tests.conftest import needs_data
from tests.fakes import FakeGrok
from tests.fixtures import DRAFT
from triage.explain import explain, facts, template_explanation

pytestmark = needs_data

GOOD = json.dumps({"sentence": "Pier 1 cap on Bellevue St over MBTA has severe spalling; "
                               "contractor repair proposed from Mar 1, 2027 (simulated finding)."})


def test_grok_error_falls_back_to_template_with_bdept():
    client = FakeGrok([RuntimeError("down"), RuntimeError("down")])
    text = explain(client, DRAFT)
    assert "B-16-117" in text
    assert "simulated" in text.lower()
    assert "Bellevue St over MBTA" in text


def test_template_is_short_and_readable():
    text = template_explanation(DRAFT)
    assert text.startswith("Piers on Bellevue St over MBTA (B-16-117): severe pier 1 cap")
    assert "Mar 1, 2027" in text
    assert len(text.split()) <= 35


def test_prompt_has_no_file_paths():
    client = FakeGrok([GOOD])
    explain(client, DRAFT)
    sent = json.dumps(client.calls[0]["messages"])
    assert ".pdf" not in sent and "bridges/" not in sent and ".csv" not in sent
    assert "file" not in facts(DRAFT)


def test_grok_sentence_is_cached_and_template_is_not():
    assert explain(FakeGrok([GOOD]), DRAFT).startswith("Pier 1 cap")
    # second call: served from the store, no Grok call needed
    assert explain(FakeGrok([]), DRAFT).startswith("Pier 1 cap")

    other = DRAFT.model_copy(update={"item_id": "other#1"})
    assert explain(FakeGrok([RuntimeError("x"), RuntimeError("x")]), other) == template_explanation(other)
    # template not cached: a later call asks Grok again
    again = FakeGrok([GOOD])
    assert explain(again, other).startswith("Pier 1 cap")
    assert len(again.calls) == 1


def test_too_long_or_unlabeled_sentences():
    long = json.dumps({"sentence": " ".join(["word"] * 40)})
    assert explain(FakeGrok([long]), DRAFT) == template_explanation(DRAFT)
    bare = json.dumps({"sentence": "Pier 1 cap needs contractor repair from Mar 1, 2027."})
    other = DRAFT.model_copy(update={"item_id": "bare#1"})
    assert explain(FakeGrok([bare]), other).endswith("(simulated finding)")
