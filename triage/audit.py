"""Audit log: every model call, fired check, decision and export, recorded in the store."""

import sys
from typing import Literal

from triage.store import get_store

EventKind = Literal["model_call", "check_fired", "decision", "export"]


def log_event(kind: EventKind, **fields) -> None:
    """Record one event. Never raises: a logging failure must not stop the pipeline or the UI."""
    try:
        get_store().log_event(kind, fields)
    except Exception as exc:  # noqa: BLE001 - deliberate: auditing is best-effort here, warn loudly
        print(f"WARNING: audit log_event({kind}) failed: {exc}", file=sys.stderr)
