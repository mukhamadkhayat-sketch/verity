"""Agent loop: an explicit state machine.

    plan -> act (fetch) -> verify -> file -> brief -> done

Each transition writes a trace event. The loop never crashes on a
single bad fetch or a failed quote: failures are recorded and the run
continues with what it has, then ends cleanly (or with a recorded
error event if nothing at all could be fetched).

Day 2 hooks (not yet implemented — see SAFETY.md): the firewall,
policy engine, kill switch and live monitor will slot in here as
explicit states/guards, not as afterthoughts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .brief import write_brief
from .config import Settings, Topic
from .library import FiledPaper, Library
from .llm import LlmProvider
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


class AgentLoop:
    def __init__(self, settings: Settings, provider: LlmProvider, data_dir: Path | None = None) -> None:
        self.settings = settings
        self.provider = provider
        self.data_dir = Path(data_dir) if data_dir else settings.data_dir
        self.library = Library(self.data_dir)

    def run(self, topic: Topic, max_papers: int | None = None) -> RunResult:
        run_id = new_run_id()
        trace_path = self.data_dir / "traces" / f"run-{run_id}.jsonl"
        tracer = Tracer(trace_path, run_id=run_id)
        max_papers = max_papers or self.settings.max_papers

        # --- plan ---
        tracer.event("plan", "run_started", topic=topic.name, query=topic.query,
                     max_papers=max_papers, provider=getattr(self.provider, "__class__", type(self.provider)).__name__)

        # --- act (fetch) ---
        papers, errors = search_topic(
            topic.query, topic.rss_feeds, max_papers=max_papers,
            timeout=self.settings.timeout_seconds,
        )
        tracer.event("fetch", "sources_fetched", papers_found=len(papers),
                     arxiv_and_rss_errors=errors)
        for error in errors:
            tracer.event("error", "source_fetch_failed", error=error)

        # --- verify + file (per paper) ---
        filed: list[FiledPaper] = []
        quotes_verified = 0
        quotes_failed = 0
        for paper in papers:
            summary = self.provider.summarise(paper)
            checks = verify_quotes(summary.quotes, paper.abstract, paper.source_id)
            verified = sum(1 for c in checks if c.status == "verified")
            failed = sum(1 for c in checks if c.status == "failed")
            quotes_verified += verified
            quotes_failed += failed
            tracer.event("verify", "paper_verified", source_id=paper.source_id,
                         title=paper.title, quotes=len(checks),
                         verified=verified, failed=failed)
            filed_paper = self.library.file_paper(
                paper, summary.text, checks, filed_at=utc_now_iso(),
                provider=summary.provider,
            )
            filed.append(filed_paper)
            tracer.event("file", "paper_filed", source_id=paper.source_id,
                         is_new=filed_paper.is_new,
                         note_path=str(filed_paper.note_path) if filed_paper.note_path else None)

        # --- brief ---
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
        )
        tracer.event("done", "run_finished", **_result_summary(result))
        return result


def _result_summary(result: RunResult) -> dict:
    return {
        "papers_found": result.papers_found,
        "papers_filed": result.papers_filed,
        "papers_duplicate": result.papers_duplicate,
        "quotes_verified": result.quotes_verified,
        "quotes_failed": result.quotes_failed,
        "brief_path": str(result.brief_path) if result.brief_path else None,
        "errors": result.errors,
    }
