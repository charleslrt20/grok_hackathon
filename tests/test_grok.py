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


def _rate_limited(retry_after: str | None = None):
    import httpx
    import openai

    headers = {"retry-after": retry_after} if retry_after else {}
    response = httpx.Response(429, headers=headers, request=httpx.Request("POST", "https://api.x.ai/v1/chat/completions"))
    return openai.RateLimitError("Error code: 429", response=response, body=None)


def test_chat_json_waits_out_rate_limits(monkeypatch):
    import triage.grok as grok

    waits = []
    monkeypatch.setattr(grok, "_sleep", waits.append)
    fake = FakeGrok([_rate_limited("3"), _rate_limited(), _rate_limited(), '{"x": 5}'])
    assert chat_json(fake, MESSAGES, X).x == 5
    assert waits == [3.0, 20.0, 40.0]  # Retry-After first, then backoff; not counted as the one retry


def test_chat_json_gives_up_after_rate_limit_budget(monkeypatch):
    import triage.grok as grok

    monkeypatch.setattr(grok, "_sleep", lambda s: None)
    fake = FakeGrok([_rate_limited()] * 20)
    with pytest.raises(GrokError):
        chat_json(fake, MESSAGES, X)
    assert len(fake.calls) <= 12
