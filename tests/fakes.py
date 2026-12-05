"""A stand-in for the OpenAI client pointed at Grok. Tests never call the real API."""

from types import SimpleNamespace


class FakeGrok:
    """Returns queued responses in order from `.chat.completions.create(**kw)`.

    Each queued item is either a string (returned as the message content) or an
    Exception instance (raised). Every call's keyword arguments are kept in `.calls`.
    """

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.calls.append(kw)
        if not self._responses:
            raise AssertionError("FakeGrok ran out of queued responses")
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        message = SimpleNamespace(content=item)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=None)
