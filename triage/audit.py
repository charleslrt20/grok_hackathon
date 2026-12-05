"""Audit log and engineer sign-off.

Every model call, fired check, decision and export is recorded in the store. Decisions
are append-only: a later decision on the same item replaces the earlier one in
`store.decisions()`, but both stay in the log.
"""

import sys
from datetime import datetime, timezone
from typing import Literal

from triage.models import Decision
from triage.store import Store, get_store

EventKind = Literal["model_call", "check_fired", "decision", "export"]
ACTIONS = ("approve", "edit", "reject")


def log_event(kind: EventKind, **fields) -> None:
    """Record one event. Never raises: a logging failure must not stop the pipeline or the UI."""
    try:
        get_store().log_event(kind, fields)
    except Exception as exc:  # noqa: BLE001 - deliberate: auditing is best-effort here, warn loudly
        print(f"WARNING: audit log_event({kind}) failed: {exc}", file=sys.stderr)


def make_decision(
    item_id: str,
    action: str,
    engineer: str,
    reason: str = "",
    edits: dict | None = None,
) -> Decision:
    """Build a sign-off decision, refusing incomplete ones.

    Raises ValueError when the engineer name is empty, the action is unknown, a reject
    has no reason, or an edit changes nothing.
    """
    engineer = (engineer or "").strip()
    reason = (reason or "").strip()
    edits = {k: str(v) for k, v in (edits or {}).items() if v is not None and str(v) != ""}
    if not engineer:
        raise ValueError("Enter the engineer's name before signing off.")
    if action not in ACTIONS:
        raise ValueError(f"Unknown action {action!r}; expected one of {ACTIONS}.")
    if action == "reject" and not reason:
        raise ValueError("A rejection needs a reason.")
    if action == "edit" and not edits:
        raise ValueError("An edit must change at least one field.")
    return Decision(
        item_id=item_id,
        action=action,
        engineer=engineer,
        reason=reason,
        edits=edits if action == "edit" else {},
        at=datetime.now(timezone.utc),
    )


def record_decision(store: Store, run_id: int, d: Decision) -> None:
    """Save the decision and log it in the same store's audit trail."""
    store.add_decision(run_id, d)
    store.log_event(
        "decision",
        {
            "run_id": run_id,
            "item_id": d.item_id,
            "action": d.action,
            "engineer": d.engineer,
            "reason": d.reason,
            "edits": d.edits,
        },
    )
