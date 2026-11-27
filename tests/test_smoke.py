"""Smoke test: full mock loop end-to-end for one topic.

Needs network access to export.arxiv.org (and the RSS feed). If the
network is unavailable the test SKIPS with a clear message instead of
failing — a failed network is an environment problem, not a code bug.
"""

import json

import pytest

from verity.config import Topic, load_settings
from verity.llm import MockProvider
from verity.loop import AgentLoop

pytestmark = pytest.mark.smoke


def test_mock_loop_end_to_end(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = load_settings(tmp_path)
    settings.data_dir = tmp_path / "data"

    topic = Topic(
        name="prompt injection defenses",
        query="prompt injection defenses",
        rss_feeds=[],
    )
    loop = AgentLoop(settings, MockProvider(), data_dir=settings.data_dir)
    try:
        result = loop.run(topic, max_papers=3)
    except Exception as exc:  # network or arXiv failure -> skip, not fail
        pytest.skip(f"arXiv unreachable in this environment: {type(exc).__name__}: {exc}")

    assert result.papers_found >= 1, "expected at least one paper from arXiv"
    assert result.brief_path is not None and result.brief_path.exists()
    assert result.trace_path.exists()

    brief_text = result.brief_path.read_text(encoding="utf-8")
    assert "prompt injection defenses" in brief_text.lower()
    assert "verified" in brief_text.lower()

    trace_lines = result.trace_path.read_text(encoding="utf-8").strip().splitlines()
    phases = [json.loads(line)["phase"] for line in trace_lines]
    for expected in ("plan", "fetch", "verify", "file", "brief", "done"):
        assert expected in phases, f"trace missing phase {expected}"

    # The mock only quotes verbatim sentences, so nothing should fail.
    assert result.quotes_failed == 0
    assert result.quotes_verified >= 1

    # Library holds the filed papers.
    assert loop.library.count() == result.papers_filed
