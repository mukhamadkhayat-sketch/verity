"""Agent loop: an explicit state machine.

    plan -> act (fetch) -> verify -> file -> brief -> done

Each transition writes a trace event. The loop never crashes on a
single bad fetch or a failed quote: failures are recorded and the run
continues with what it has, then ends cleanly (or with a recorded
error event if nothing at all could be fetched).

Day 2 guards (enforced in code, see SAFETY.md):
- Input firewall (verity/firewall.py): every fetched abstract is
  scanned before it reaches the LLM. Blocked content is quarantined:
  never summarised, never filed, never briefed — the paper is skipped
  and the run continues with the rest.
- Policy engine (verity/policy.py): every tool action is checked
  against the per-step allowlist before it runs; budget caps on
  papers, fetches, runtime and files written.
- Kill switch (verity/kill.py): checked between steps; a STOP file or
  SIGTERM/SIGINT ends the run with a clean "shutdown" trace event,
  not a crash.
- Live monitor (verity/monitor.py): data/status.json + status.html
  updated on every transition.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from .brief import write_brief
from .config import Settings, Topic
from .firewall import FirewallVerdict, scan as firewall_scan
from .kill import KillRequested, KillSwitch
from .library import FiledPaper, Library
from .llm import LlmProvider
from .monitor import Monitor
from .policy import Policy
from .sources import Paper, search_topic
from .trace import Tracer, new_run_id, utc_now_iso
from .verify import verify_quotes


@dataclass
class RunResult:
    run_id: str
    topic: str
    papers_found: int
    papers_filed: int
    papers_duplicate: int
    quotes_verified: int
    quotes_failed: int
    brief_path: Path | None
    trace_path: Path
    errors: list[str] = field(default_factory=list)
    papers_blocked: int = 0


class AgentLoop:
    def __init__(
        self,
        settings: Settings,
        provider: LlmProvider,
        data_dir: Path | None = None,
        stop_file: Path | None = None,
        status_dir: Path | None = None,
    ) -> None:
        self.settings = settings
        self.provider = provider
        self.data_dir = Path(data_dir) if data_dir else settings.data_dir
        self.stop_file = Path(stop_file) if stop_file else self.data_dir / "STOP"
        self.status_dir = Path(status_dir) if status_dir else self.data_dir
        self.library = Library(self.data_dir)

    def run(self, topic: Topic, max_papers: int | None = None) -> RunResult:
        run_id = new_run_id()
        trace_path = self.data_dir / "traces" / f"run-{run_id}.jsonl"
        tracer = Tracer(trace_path, run_id=run_id)
        max_papers = max_papers or self.settings.max_papers
        started = time.monotonic()

        policy = Policy()
        kill = KillSwitch(stop_file=self.stop_file, tracer=tracer)
        monitor = Monitor(self.status_dir, run_id=run_id)
        kill.arm()

        filed: list[FiledPaper] = []
        quotes_verified = 0
        quotes_failed = 0
        papers_blocked = 0
        papers_found = 0
        errors: list[str] = []

        def elapsed() -> float:
            return time.monotonic() - started

        def budget_used() -> dict:
            return {
                "papers_found": papers_found,
                "papers_filed": sum(1 for fp in filed if fp.is_new),
                "papers_blocked": papers_blocked,
                "files_written": len(filed),
                "runtime_seconds": round(elapsed(), 1),
            }

        try:
            # --- plan ---
            monitor.update("plan", f"topic: {topic.name}", budget_used())
            tracer.event("plan", "run_started", topic=topic.name, query=topic.query,
                         max_papers=max_papers, provider=getattr(self.provider, "__class__", type(self.provider)).__name__)

            # --- act (fetch) ---
            kill.check()
            policy.enforce("search_topic", "fetch")
            policy.check_runtime(elapsed())
            monitor.update("fetch", f"fetching: {topic.query}", budget_used())
            papers, errors = search_topic(
                topic.query, topic.rss_feeds, max_papers=max_papers,
                timeout=self.settings.timeout_seconds,
            )
            policy.check_papers(len(papers))
            papers_found = len(papers)
            tracer.event("fetch", "sources_fetched", papers_found=len(papers),
                         arxiv_and_rss_errors=errors)
            for error in errors:
                tracer.event("error", "source_fetch_failed", error=error)
            monitor.update("fetch", f"fetched {len(papers)} paper(s)", budget_used())

            # --- verify + file (per paper) ---
            for paper in papers:
                kill.check()
                policy.check_runtime(elapsed())

                # Firewall: scan fetched content BEFORE it reaches the LLM.
                # Title and abstract are scanned separately (and a paper
                # is blocked if either is blocked): the structured-data
                # check in the firewall (malformed JSON) only fires on
                # content that *starts* with { or [, which a prepended
                # title would hide. Scanning both parts keeps the gate
                # identical-or-stricter for every other pattern.
                title_verdict = firewall_scan(paper.title)
                abstract_verdict = firewall_scan(paper.abstract)
                if title_verdict.blocked or abstract_verdict.blocked:
                    matches = sorted(
                        set(title_verdict.matches) | set(abstract_verdict.matches)
                    )
                    risks = {"low": 0, "medium": 1, "high": 2}
                    worst_risk = max(
                        (title_verdict.risk, abstract_verdict.risk),
                        key=lambda r: risks.get(r, 0),
                    )
                    reasons = [
                        v.reason
                        for v in (title_verdict, abstract_verdict)
                        if v.blocked and v.reason
                    ]
                    verdict = FirewallVerdict(
                        blocked=True, risk=worst_risk, matches=matches,
                        reason="; ".join(reasons),
                    )
                    papers_blocked += 1
                    tracer.event("verify", "content_blocked", source_id=paper.source_id,
                                 risk=verdict.risk, matches=verdict.matches,
                                 reason=verdict.reason)
                    monitor.update("verify", f"blocked {paper.source_id} ({verdict.risk})",
                                   budget_used())
                    continue

                monitor.update("summarise", f"summarising {paper.source_id}", budget_used())
                policy.enforce("llm.summarise", "summarise")
                summary = self.provider.summarise(paper)

                monitor.update("verify", f"verifying {paper.source_id}", budget_used())
                policy.enforce("verify_quotes", "verify")
                checks = verify_quotes(summary.quotes, paper.abstract, paper.source_id)
                verified = sum(1 for c in checks if c.status == "verified")
                failed = sum(1 for c in checks if c.status == "failed")
                quotes_verified += verified
                quotes_failed += failed
                tracer.event("verify", "paper_verified", source_id=paper.source_id,
                             title=paper.title, quotes=len(checks),
                             verified=verified, failed=failed)

                monitor.update("file", f"filing {paper.source_id}", budget_used())
                policy.enforce("library.file_paper", "file")
                policy.check_files(len(filed) + 1)
                filed_paper = self.library.file_paper(
                    paper, summary.text, checks, filed_at=utc_now_iso(),
                    provider=summary.provider,
                )
                filed.append(filed_paper)
                tracer.event("file", "paper_filed", source_id=paper.source_id,
                             is_new=filed_paper.is_new,
                             note_path=str(filed_paper.note_path) if filed_paper.note_path else None)

            # --- brief ---
            kill.check()
            policy.check_runtime(elapsed())
            monitor.update("brief", f"writing brief for {len(filed)} paper(s)", budget_used())
            policy.enforce("brief.write_brief", "brief")
            brief_path = write_brief(self.data_dir, topic.name, filed, run_id)
            tracer.event("brief", "brief_written", path=str(brief_path), papers=len(filed))

            result = RunResult(
                run_id=run_id,
                topic=topic.name,
                papers_found=len(papers),
                papers_filed=sum(1 for fp in filed if fp.is_new),
                papers_duplicate=sum(1 for fp in filed if not fp.is_new),
                quotes_verified=quotes_verified,
                quotes_failed=quotes_failed,
                brief_path=brief_path,
                trace_path=trace_path,
                errors=errors,
                papers_blocked=papers_blocked,
            )
            monitor.update("done", "run finished", budget_used())
            monitor.finish("done")
            tracer.event("done", "run_finished", **_result_summary(result))
            return result

        except KillRequested as exc:
            # Clean shutdown: trace it, update the monitor, return a
            # result — never crash the CLI.
            reason = exc.reason or "stop requested"
            errors = [*errors, f"stopped: {reason}"]
            tracer.event("shutdown", "kill_switch_stopped", reason=reason,
                         papers_filed=len(filed), papers_blocked=papers_blocked)
            monitor.update("stopped", reason, budget_used())
            monitor.finish("stopped")
            return RunResult(
                run_id=run_id,
                topic=topic.name,
                papers_found=papers_found,
                papers_filed=sum(1 for fp in filed if fp.is_new),
                papers_duplicate=sum(1 for fp in filed if not fp.is_new),
                quotes_verified=quotes_verified,
                quotes_failed=quotes_failed,
                brief_path=None,
                trace_path=trace_path,
                errors=errors,
                papers_blocked=papers_blocked,
            )
        finally:
            kill.disarm()


def _result_summary(result: RunResult) -> dict:
    return {
        "papers_found": result.papers_found,
        "papers_filed": result.papers_filed,
        "papers_duplicate": result.papers_duplicate,
        "quotes_verified": result.quotes_verified,
        "quotes_failed": result.quotes_failed,
        "papers_blocked": result.papers_blocked,
        "brief_path": str(result.brief_path) if result.brief_path else None,
        "errors": result.errors,
    }
