"""CLI entry point.

Usage:
    python -m verity run --topic "prompt injection defenses" --mock --max-papers 3

--mock uses the built-in extractive mock provider (default when no LLM
credentials are configured): no key, no cost, fully offline after the
arXiv/RSS fetch. Without --mock and with VERITY_LLM_* set in .env, the
real OpenAI-compatible provider is used.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import Topic, load_settings
from .llm import make_provider
from .loop import AgentLoop


def _find_topic(settings, topic_name: str) -> Topic:
    for topic in settings.topics:
        if topic.name.lower() == topic_name.lower():
            return topic
    # Ad-hoc topic: not in topics.yaml — use the name as the arXiv query.
    return Topic(name=topic_name, query=topic_name, rss_feeds=[])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="verity", description="Verity — research watchdog that verifies before it files.")
    sub = parser.add_subparsers(dest="command", required=True)

    run_parser = sub.add_parser("run", help="Run one topic end-to-end.")
    run_parser.add_argument("--topic", required=True, help="Topic name (from topics.yaml, or ad-hoc).")
    run_parser.add_argument("--mock", action="store_true", help="Use the built-in mock LLM provider (no key, $0).")
    run_parser.add_argument("--max-papers", type=int, default=3, help="Max papers to fetch (default 3).")
    run_parser.add_argument("--stop-file", default=None,
                            help="Path of the STOP file for the kill switch (default: data/STOP).")
    run_parser.add_argument("--status-dir", default=None,
                            help="Directory for live status files (default: same as data dir).")

    args = parser.parse_args(argv)

    root = Path.cwd()
    settings = load_settings(root)
    topic = _find_topic(settings, args.topic)
    provider = make_provider(
        use_mock=args.mock,
        base_url=settings.llm.base_url,
        api_key=settings.llm.api_key,
        model=settings.llm.model,
    )
    print(f"Verity run — topic: {topic.name} (provider: {provider.__class__.__name__})")

    loop = AgentLoop(settings, provider,
                     stop_file=Path(args.stop_file) if args.stop_file else None,
                     status_dir=Path(args.status_dir) if args.status_dir else None)
    result = loop.run(topic, max_papers=args.max_papers)

    print(f"Papers found: {result.papers_found} "
          f"(filed new: {result.papers_filed}, duplicates: {result.papers_duplicate}, "
          f"blocked by firewall: {result.papers_blocked})")
    print(f"Quotes verified: {result.quotes_verified} · failed: {result.quotes_failed}")
    print(f"Brief: {result.brief_path}")
    print(f"Trace: {result.trace_path}")
    if result.errors:
        print("Source errors (recorded in trace, run continued):")
        for error in result.errors:
            print(f"  - {error}")
    if result.papers_found == 0:
        print("WARNING: no papers fetched — check network access to export.arxiv.org.")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
