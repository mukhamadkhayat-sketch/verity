"""Trace: append-only JSONL audit log. One line per event.

Every event carries: run_id, ts (UTC ISO), phase, event, details.
Phases: plan / fetch / verify / file / brief / done / error.

The trace is the receipt: README claims are judged against it, so the
loop writes an event for every observation, decision, tool call and
result — including failures.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path


def new_run_id() -> str:
    return uuid.uuid4().hex[:12]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Tracer:
    def __init__(self, path: Path, run_id: str | None = None) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id or new_run_id()

    def event(self, phase: str, event: str, **details: object) -> dict:
        record = {
            "run_id": self.run_id,
            "ts": utc_now_iso(),
            "phase": phase,
            "event": event,
            "details": details,
        }
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        return record

    def line_count(self) -> int:
        if not self.path.exists():
            return 0
        with self.path.open(encoding="utf-8") as fh:
            return sum(1 for _ in fh)
