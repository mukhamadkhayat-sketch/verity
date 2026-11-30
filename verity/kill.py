"""Kill switch: stop a run cleanly, from inside or outside the process.

Two stop channels, both cheap and safe:

1. A STOP file (default ``data/STOP``). Any operator — or another
   process — can create it; the loop checks for it between steps and
   shuts down cleanly instead of being killed mid-write.
2. A SIGTERM / SIGINT handler. The handler does NOTHING but set a
   flag: signal handlers must never do I/O, logging, or file writes,
   because they run in an async-signal context where those calls are
   unsafe. The loop notices the flag at the next ``check()`` and then
   performs the orderly shutdown (trace event, monitor update) in
   normal code.

``request_stop()`` is the programmatic equivalent: it writes the STOP
file and sets the flag. ``check()`` raises ``KillRequested`` whenever
either channel has fired; a loop that calls ``check()`` between steps
can therefore always exit gracefully, never crash.

Fresh code, written for the Verity hackathon (Day 2). No code copied
from any other project.
"""

from __future__ import annotations

import signal
from pathlib import Path
from typing import Any

DEFAULT_STOP_FILENAME = "STOP"


class KillRequested(Exception):
    """Raised by KillSwitch.check() when a stop has been requested."""

    def __init__(self, reason: str = "stop requested") -> None:
        super().__init__(reason)
        self.reason = reason


class KillSwitch:
    """Flag + STOP file + signal handlers for a graceful shutdown."""

    def __init__(self, stop_file: Path | None = None, tracer: Any | None = None) -> None:
        self.stop_file = Path(stop_file) if stop_file else Path("data") / DEFAULT_STOP_FILENAME
        self.tracer = tracer
        self._stopped = False
        self._reason = ""
        self._old_handlers: dict[int, Any] = {}
        self._armed = False

    # -- signal handling: the handler ONLY sets the flag ----------------
    def _handler(self, signum: int, frame: Any) -> None:  # noqa: ARG002
        self._stopped = True
        if not self._reason:
            name = signal.Signals(signum).name if signum in signal.Signals._value2member_map_ else str(signum)
            self._reason = f"signal {name} received"

    def arm(self) -> None:
        """Install SIGTERM/SIGINT handlers that only set the stop flag.

        Safe to call from a non-main thread: signal installation is
        skipped there (``signal.signal`` raises ValueError) and the
        STOP-file channel still works.
        """
        if self._armed:
            return
        for sig in (signal.SIGTERM, signal.SIGINT):
            try:
                self._old_handlers[sig] = signal.getsignal(sig)
                signal.signal(sig, self._handler)
            except (ValueError, OSError, RuntimeError):
                # Not the main thread, or signals unavailable: the
                # STOP-file channel remains the stop mechanism.
                continue
        self._armed = True

    def disarm(self) -> None:
        """Restore the previous signal handlers (best effort)."""
        if not self._armed:
            return
        for sig, old in self._old_handlers.items():
            try:
                signal.signal(sig, old)
            except (ValueError, OSError, RuntimeError):
                continue
        self._old_handlers.clear()
        self._armed = False

    # -- programmatic / external stop ------------------------------------
    def request_stop(self, reason: str = "stop requested") -> None:
        """Request a stop: write the STOP file and set the flag."""
        self._stopped = True
        self._reason = reason
        try:
            self.stop_file.parent.mkdir(parents=True, exist_ok=True)
            self.stop_file.write_text(reason + "\n", encoding="utf-8")
        except OSError:
            # A failed STOP-file write must not crash the caller; the
            # in-memory flag still stops the run.
            pass

    def is_stopped(self) -> bool:
        """True when the flag is set or the STOP file exists."""
        if self._stopped:
            return True
        if self.stop_file.exists():
            self._stopped = True
            if not self._reason:
                try:
                    content = self.stop_file.read_text(encoding="utf-8").strip()
                except OSError:
                    content = ""
                self._reason = content or "STOP file present"
            return True
        return False

    def check(self) -> None:
        """Raise KillRequested if a stop has been requested."""
        if self.is_stopped():
            raise KillRequested(self._reason or "stop requested")

    @property
    def reason(self) -> str:
        return self._reason
