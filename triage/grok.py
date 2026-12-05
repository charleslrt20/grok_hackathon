"""Grok via the OpenAI SDK, returning validated pydantic objects."""

import hashlib
import os
import time

import openai
from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, ValidationError

from triage.audit import log_event

DEFAULT_MODEL = "grok-4.6"

# Waits (seconds) after an HTTP 429 before trying the same request again. Rate limits are
# per minute, so these are patient; they do not use up the one retry for a bad reply.
RATE_LIMIT_WAITS = (10.0, 20.0, 40.0, 60.0, 60.0)
_sleep = time.sleep  # replaced in tests


class GrokError(Exception):
    """Grok did not return a valid answer after one retry."""


def get_client() -> OpenAI:
    load_dotenv()
    return OpenAI(api_key=os.environ["XAI_API_KEY"], base_url="https://api.x.ai/v1")


def chat_json(
    client,
    messages: list[dict],
    schema: type[BaseModel],
    model: str | None = None,
    audit: dict | None = None,
) -> BaseModel:
    """Ask Grok for JSON matching `schema`; retry once on a bad reply or API error, then raise GrokError.

    `audit` adds context (file, pages, prompt_version) to the model_call audit event.
    """
    model = model or os.environ.get("GROK_MODEL", DEFAULT_MODEL)
    response_format = {
        "type": "json_schema",
        "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema()},
    }
    msgs = list(messages)
    last_error: Exception | None = None

    for attempt in (1, 2):
        try:
            resp = _create(client, model=model, messages=msgs, response_format=response_format)
        except Exception as exc:  # noqa: BLE001 - any API/network failure gets one retry
            last_error = exc
            _log(model, attempt, None, None, exc, audit)
            continue

        content = resp.choices[0].message.content or ""
        try:
            result = schema.model_validate_json(content)
        except ValidationError as exc:
            last_error = exc
            _log(model, attempt, content, getattr(resp, "usage", None), exc, audit)
            msgs = msgs + [
                {"role": "assistant", "content": content},
                {
                    "role": "user",
                    "content": f"Your reply was not valid JSON for the schema: {exc}. Reply with valid JSON only.",
                },
            ]
            continue

        _log(model, attempt, content, getattr(resp, "usage", None), None, audit)
        return result

    raise GrokError(f"Grok failed twice: {last_error}") from last_error


def _retry_after(exc: Exception) -> float | None:
    response = getattr(exc, "response", None)
    try:
        return min(float(response.headers["retry-after"]), 60.0)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def _create(client, **kwargs):
    """client.chat.completions.create, waiting out rate limits (429) with backoff."""
    for wait in (*RATE_LIMIT_WAITS, None):
        try:
            return client.chat.completions.create(**kwargs)
        except openai.RateLimitError as exc:
            if wait is None:
                raise
            _sleep(_retry_after(exc) or wait)


def _log(model, attempt, content, usage, error, audit) -> None:
    log_event(
        "model_call",
        model=model,
        attempt=attempt,
        ok=error is None,
        error=str(error)[:500] if error else None,
        response_sha256=hashlib.sha256(content.encode()).hexdigest() if content is not None else None,
        usage=usage.model_dump() if hasattr(usage, "model_dump") else None,
        **(audit or {}),
    )
