import pytest
from pydantic import BaseModel

from tests.fakes import FakeGrok
from triage.grok import GrokError, chat_json
from triage.store import get_store

MESSAGES = [{"role": "user", "content": "Return x."}]


class X(BaseModel):
    x: int


def test_chat_json_parses_first_reply():
    fake = FakeGrok(['{"x": 1}'])
    assert chat_json(fake, MESSAGES, X).x == 1
    assert len(fake.calls) == 1


def test_chat_json_retries_then_parses():
    fake = FakeGrok(["not json", '{"x": 1}'])
    assert chat_json(fake, MESSAGES, X).x == 1
    assert len(fake.calls) == 2
    # the retry tells the model what was wrong
    assert "not valid" in fake.calls[1]["messages"][-1]["content"]


def test_chat_json_retries_after_api_error():
    fake = FakeGrok([TimeoutError("timed out"), '{"x": 2}'])
    assert chat_json(fake, MESSAGES, X).x == 2


def test_chat_json_raises_after_two_failures():
    with pytest.raises(GrokError):
        chat_json(FakeGrok(["bad", "bad"]), MESSAGES, X)


def test_chat_json_requests_json_schema():
    fake = FakeGrok(['{"x": 1}'])
    chat_json(fake, MESSAGES, X)
    rf = fake.calls[0]["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["name"] == "X"


def test_chat_json_logs_model_call():
    chat_json(FakeGrok(['{"x": 1}']), MESSAGES, X, audit={"file": "bridges/a.pdf"})
    events = get_store().events("model_call")
    assert len(events) == 1 and events[0]["payload"]["file"] == "bridges/a.pdf"
