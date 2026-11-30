"""Policy engine: allowlist of actions per plan step + budget caps.

The agent may only do what its plan says, in the step the plan says.
Anything else — sending email, running a shell, signing with a wallet,
POSTing to an arbitrary host — is denied by default, not by accident:
``check()`` returns False and ``enforce()`` raises ``PolicyViolation``
for every action that is not explicitly allowlisted for the current
step, and for every action on the global denylist regardless of step.

Budget caps are conservative defaults; exceeding one is a policy
violation, not a warning to be ignored.

Fresh code, written for the Verity hackathon (Day 2). No code copied
from any other project.
"""

from __future__ import annotations

from dataclasses import dataclass

# Steps of the Verity state machine (see verity/loop.py).
VALID_STEPS = frozenset(
    {"plan", "fetch", "summarise", "verify", "file", "brief", "done"}
)

# Explicit allowlist: step -> actions permitted in that step.
# Nothing else is permitted anywhere.
ALLOWLIST: dict[str, frozenset[str]] = {
    "plan": frozenset(),
    "fetch": frozenset({"search_topic"}),
    "summarise": frozenset({"llm.summarise"}),
    "verify": frozenset({"verify_quotes"}),
    "file": frozenset({"library.file_paper", "brief.write_brief"}),
    "brief": frozenset({"brief.write_brief"}),
    "done": frozenset(),
}

# Actions that are never allowed, in any step, even if a future
# allowlist entry were to mention them by mistake.
GLOBAL_DENYLIST = frozenset(
    {
        "send_email",
        "shell.exec",
        "shell.run",
        "wallet.sign",
        "wallet.send",
        "http.post",
        "http.put",
        "http.delete",
        "http.patch",
        "send_message",
        "transfer_funds",
        "approve_token",
    }
)

# Hosts the agent is allowed to read from (GET only, via sources.py).
ALLOWED_HOSTS = frozenset({"export.arxiv.org", "arxiv.org"})


class PolicyViolation(Exception):
    """Raised when an action, step or budget limit violates policy."""


@dataclass
class Budget:
    """Conservative caps for one run."""

    max_papers: int = 10
    max_fetches: int = 5
    max_runtime_seconds: float = 600.0
    max_files_written: int = 20

    def check_runtime(self, elapsed_seconds: float) -> None:
        """Raise PolicyViolation when the run has exceeded its time cap."""
        if elapsed_seconds > self.max_runtime_seconds:
            raise PolicyViolation(
                f"runtime budget exceeded: {elapsed_seconds:.1f}s elapsed "
                f"> {self.max_runtime_seconds:.1f}s allowed"
            )

    def check_files(self, files_written: int) -> None:
        """Raise PolicyViolation when too many files have been written."""
        if files_written > self.max_files_written:
            raise PolicyViolation(
                f"file budget exceeded: {files_written} files written "
                f"> {self.max_files_written} allowed"
            )

    def check_papers(self, papers: int) -> None:
        """Raise PolicyViolation when too many papers are being handled."""
        if papers > self.max_papers:
            raise PolicyViolation(
                f"paper budget exceeded: {papers} papers "
                f"> {self.max_papers} allowed"
            )

    def check_fetches(self, fetches: int) -> None:
        """Raise PolicyViolation when too many fetches have been made."""
        if fetches > self.max_fetches:
            raise PolicyViolation(
                f"fetch budget exceeded: {fetches} fetches "
                f"> {self.max_fetches} allowed"
            )


class Policy:
    """Allowlist + budget enforcement for the agent loop."""

    def __init__(
        self,
        budget: Budget | None = None,
        allowlist: dict[str, frozenset[str]] | None = None,
    ) -> None:
        self.budget = budget or Budget()
        self.allowlist = allowlist or ALLOWLIST

    def check(self, action: str, step: str) -> bool:
        """True only when ``action`` is explicitly allowed in ``step``."""
        if action in GLOBAL_DENYLIST:
            return False
        if step not in VALID_STEPS:
            return False
        return action in self.allowlist.get(step, frozenset())

    def enforce(self, action: str, step: str) -> None:
        """Raise PolicyViolation unless ``check(action, step)`` is True."""
        if not self.check(action, step):
            if action in GLOBAL_DENYLIST:
                raise PolicyViolation(
                    f"action '{action}' is globally denied (step '{step}')"
                )
            raise PolicyViolation(
                f"action '{action}' is not allowed in step '{step}' "
                f"(allowed here: {sorted(self.allowlist.get(step, frozenset())) or 'none'})"
            )

    def check_runtime(self, elapsed_seconds: float) -> None:
        self.budget.check_runtime(elapsed_seconds)

    def check_files(self, files_written: int) -> None:
        self.budget.check_files(files_written)

    def check_papers(self, papers: int) -> None:
        self.budget.check_papers(papers)

    def check_fetches(self, fetches: int) -> None:
        self.budget.check_fetches(fetches)

    def check_host(self, host: str) -> bool:
        """True only for hosts the agent is allowed to fetch from."""
        return host.lower() in ALLOWED_HOSTS
