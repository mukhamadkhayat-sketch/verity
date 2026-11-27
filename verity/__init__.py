"""Verity — research watchdog that verifies before it files.

A small autonomous research agent for the Agentware Hackathon (track T3,
Research & Study). It watches research sources for a topic, fetches new
papers, summarises them with citations, verifies every citation verbatim
against the source text, files them in a local library, and writes a ranked
reading brief — leaving a full JSONL audit trace of every run.

Day 1 vertical slice: core loop + arXiv/RSS sources + SQLite library +
JSONL trace + honest mock LLM provider. Firewall, policy engine, kill
switch and live monitoring are planned for Day 2 (see SAFETY.md).
"""

__version__ = "0.1.0"
