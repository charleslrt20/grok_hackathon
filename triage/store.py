"""Shared state: Grok extractions, explanations, runs, sign-off decisions, audit events.

Every module reads and writes shared state through `get_store()`. Task 0 ships the
local JSON store; Task S1 adds the Supabase store behind the same interface.
"""

import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

from triage.config import CACHE_DIR
from triage.models import Decision, Report, RunResult


class Store(Protocol):
    name: str  # "supabase" | "local"

    def get_extraction(self, report_id: str, file_sha256: str, prompt_version: str) -> Report | None: ...
    def put_extraction(self, report: Report, file_sha256: str, prompt_version: str) -> None: ...
    def get_explanation(self, item_id: str, prompt_version: str) -> str | None: ...
    def put_explanation(self, item_id: str, prompt_version: str, text: str) -> None: ...
    def save_run(self, result: RunResult) -> int: ...
    def latest_run(self) -> tuple[int, RunResult] | None: ...
    def add_decision(self, run_id: int, d: Decision) -> None: ...
    def decisions(self, run_id: int) -> dict[str, Decision]: ...
    def log_event(self, kind: str, payload: dict) -> None: ...
    def events(self, kind: str | None = None, limit: int = 500) -> list[dict]: ...


def _safe_name(key: str) -> str:
    """Turn an id into a single safe file name (no folders, no '..')."""
    return re.sub(r"[^A-Za-z0-9._#-]", "_", key).replace("..", "_")


class LocalStore:
    """JSON files under one folder (default data/cache/).

    extract/<report_id>.json, explain/<item_id>__<prompt_version>.json,
    runs/<run_id>.json, decisions.jsonl, audit.jsonl
    """

    name = "local"

    def __init__(self, root: Path = CACHE_DIR):
        self.root = Path(root)
        self._lock = threading.Lock()

    # -- helpers --------------------------------------------------------------
    def _file(self, *parts: str) -> Path:
        path = self.root.joinpath(*parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def _append(self, name: str, record: dict) -> None:
        line = json.dumps(record, default=str)
        with self._lock, self._file(name).open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    def _read_lines(self, name: str) -> list[dict]:
        path = self.root / name
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]

    # -- extractions ----------------------------------------------------------
    def get_extraction(self, report_id, file_sha256, prompt_version):
        path = self.root / "extract" / f"{_safe_name(report_id)}.json"
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["file_sha256"] != file_sha256 or data["prompt_version"] != prompt_version:
            return None
        return Report.model_validate(data["report"])

    def put_extraction(self, report, file_sha256, prompt_version):
        record = {
            "file_sha256": file_sha256,
            "prompt_version": prompt_version,
            "report": report.model_dump(mode="json"),
        }
        self._file("extract", f"{_safe_name(report.report_id)}.json").write_text(
            json.dumps(record), encoding="utf-8"
        )

    # -- explanations ---------------------------------------------------------
    def get_explanation(self, item_id, prompt_version):
        path = self.root / "explain" / f"{_safe_name(item_id)}__{_safe_name(prompt_version)}.json"
        return json.loads(path.read_text(encoding="utf-8"))["text"] if path.exists() else None

    def put_explanation(self, item_id, prompt_version, text):
        self._file("explain", f"{_safe_name(item_id)}__{_safe_name(prompt_version)}.json").write_text(
            json.dumps({"text": text}), encoding="utf-8"
        )

    # -- runs -----------------------------------------------------------------
    def _run_ids(self) -> list[int]:
        runs = self.root / "runs"
        return sorted(int(p.stem) for p in runs.glob("*.json")) if runs.exists() else []

    def save_run(self, result):
        with self._lock:
            ids = self._run_ids()
            run_id = (ids[-1] + 1) if ids else 1
            self._file("runs", f"{run_id}.json").write_text(result.model_dump_json(), encoding="utf-8")
        return run_id

    def latest_run(self):
        ids = self._run_ids()
        if not ids:
            return None
        text = (self.root / "runs" / f"{ids[-1]}.json").read_text(encoding="utf-8")
        return ids[-1], RunResult.model_validate_json(text)

    # -- decisions (append-only) ----------------------------------------------
    def add_decision(self, run_id, d):
        self._append("decisions.jsonl", {"run_id": run_id, "decision": d.model_dump(mode="json")})

    def decisions(self, run_id):
        latest: dict[str, Decision] = {}
        for rec in self._read_lines("decisions.jsonl"):
            if rec["run_id"] == run_id:
                d = Decision.model_validate(rec["decision"])
                latest[d.item_id] = d  # later lines win
        return latest

    # -- audit events (append-only) -------------------------------------------
    def log_event(self, kind, payload):
        with self._lock:
            n = len(self._read_lines("audit.jsonl")) + 1
        self._append(
            "audit.jsonl",
            {"id": n, "at": datetime.now(timezone.utc).isoformat(), "kind": kind, "payload": payload},
        )

    def events(self, kind=None, limit=500):
        rows = [e for e in self._read_lines("audit.jsonl") if kind is None or e["kind"] == kind]
        return list(reversed(rows))[:limit]


_override: Store | None = None
_cached: Store | None = None


def set_store(store: Store | None) -> None:
    """Force the store `get_store()` returns (tests use a temp LocalStore). None clears it."""
    global _override
    _override = store


def get_store() -> Store:
    """The process-wide store. Task 0: always local. Task S1 adds Supabase when configured."""
    global _cached
    if _override is not None:
        return _override
    if _cached is None:
        _cached = LocalStore()
    return _cached
