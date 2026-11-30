"""Live monitoring: a status file + local HTML page, updated each step.

After every loop transition the monitor rewrites ``data/status.json``
(run id, step, detail, timestamp, budget used, status) and
``data/status.html`` — a small, self-contained HTML page (no CDN, no
external resources) that a human can open in a browser to see what the
run is doing right now.

The monitor must NEVER crash a run: every write is wrapped in
try/except and failures are reported to stderr only.

Fresh code, written for the Verity hackathon (Day 2). No code copied
from any other project.
"""

from __future__ import annotations

import html
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Monitor:
    """Writes data/status.json + data/status.html on every update."""

    def __init__(self, data_dir: Path, run_id: str = "") -> None:
        self.data_dir = Path(data_dir)
        self.run_id = run_id or "unknown"
        self.status = "running"
        self.step = "plan"
        self.detail = ""
        self.budget_used: dict = {}
        self.updated_at = _utc_now_iso()

    def update(self, step: str, detail: str = "", budget_used: dict | None = None) -> None:
        """Record a new step and rewrite the status files."""
        self.step = step
        self.detail = detail
        if budget_used is not None:
            self.budget_used = dict(budget_used)
        self.status = "running"
        self.updated_at = _utc_now_iso()
        self._write()

    def finish(self, status: str) -> None:
        """Mark the run finished (``status``: "done" | "stopped" | "error")."""
        self.status = status
        if status in ("done", "stopped", "error"):
            self.step = status
        self.updated_at = _utc_now_iso()
        self._write()

    # -- rendering -------------------------------------------------------
    def _payload(self) -> dict:
        return {
            "run_id": self.run_id,
            "step": self.step,
            "detail": self.detail,
            "updated_at": self.updated_at,
            "budget_used": self.budget_used,
            "status": self.status,
        }

    def _render_html(self) -> str:
        payload = self._payload()
        esc = html.escape
        budget_rows = "".join(
            f"<tr><td>{esc(str(k))}</td><td>{esc(str(v))}</td></tr>"
            for k, v in payload["budget_used"].items()
        ) or "<tr><td colspan=\"2\">(no budget data yet)</td></tr>"
        colour = {"running": "#b7791f", "done": "#276749", "stopped": "#9b2c2c"}.get(
            payload["status"], "#4a5568"
        )
        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Verity — run status</title>
<style>
body {{ font-family: system-ui, sans-serif; margin: 2em auto; max-width: 640px; color: #1a202c; }}
h1 {{ font-size: 1.4em; }}
.badge {{ display: inline-block; padding: 0.2em 0.6em; border-radius: 999px; color: #fff; background: {colour}; font-weight: 600; }}
table {{ border-collapse: collapse; width: 100%; margin-top: 1em; }}
td, th {{ border: 1px solid #cbd5e0; padding: 0.4em 0.6em; text-align: left; }}
th {{ background: #edf2f7; }}
.mono {{ font-family: monospace; }}
</style>
</head>
<body>
<h1>Verity — run status</h1>
<p>Status: <span class="badge">{esc(payload["status"])}</span></p>
<p>Step: <strong>{esc(payload["step"])}</strong></p>
<p>Detail: {esc(payload["detail"]) or "(none)"}</p>
<p>Run: <span class="mono">{esc(payload["run_id"])}</span></p>
<p>Updated: <span class="mono">{esc(payload["updated_at"])}</span></p>
<h2>Budget used</h2>
<table>
<tr><th>Item</th><th>Used</th></tr>
{budget_rows}
</table>
<p><small>Local status page — no network, no external resources. Refresh to reload.</small></p>
</body>
</html>
"""

    def _write(self) -> None:
        """Write both status files. Never raise: log to stderr instead."""
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            (self.data_dir / "status.json").write_text(
                json.dumps(self._payload(), indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            (self.data_dir / "status.html").write_text(
                self._render_html(), encoding="utf-8"
            )
        except Exception as exc:  # noqa: BLE001 - monitor must never crash a run
            print(f"[monitor] failed to write status: {exc}", file=sys.stderr)
