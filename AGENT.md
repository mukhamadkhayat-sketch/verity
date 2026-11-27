# AGENT.md — what Verity is and how it works

## Model / stack

- **Language:** Python 3.12 (stdlib + `httpx` + `feedparser` + `python-dotenv`).
- **Agent loop:** written by hand, no agent framework. Explicit state
  machine in `verity/loop.py`: plan → act (fetch) → verify → file →
  brief → done. Every transition writes a JSONL trace event
  (`verity/trace.py`).
- **LLM provider:** thin OpenAI-compatible HTTP client (`verity/llm.py`,
  `/v1/chat/completions`, no heavy SDK). **Default demo provider is the
  built-in mock** — extractive summarisation from the paper's own
  abstract, so quotes are verbatim spans and verification is real.
  A real provider is configured via `.env`
  (`VERITY_LLM_BASE_URL`, `VERITY_LLM_API_KEY`, `VERITY_LLM_MODEL`).
  Real-provider wiring + verification against its output is planned
  for Day 2.
- **Sources:** arXiv public API (no key) + RSS via feedparser.
  Best-effort fetch with bounded retries; a failed fetch is recorded
  in the trace and the run continues — never a crash.
- **Storage:** SQLite (`data/verity.db`) + Markdown notes
  (`data/notes/`), dedupe by SHA-256 content hash.
- **Verification:** every quoted span is checked verbatim (whitespace
  normalised) against the source text (`verity/verify.py`).
  `verified` / `failed` is recorded in the trace, the library, and the
  brief itself.

## What the agent can do (Day 1)

- Fetch new papers for a configured topic (arXiv + RSS).
- Summarise each paper with verbatim quotes (mock provider).
- Verify each quote against the source text.
- File papers in a local SQLite library with Markdown notes.
- Write a ranked, cited reading brief.
- Leave a complete JSONL audit trace of the run.

## What it cannot do (by design, Day 1)

- No network writes, no messages to real people, no payments, no
  credentials. Read-only fetching + local writes only.
- No input firewall, policy engine, kill switch, or live monitoring
  yet — those are Day 2 (see `SAFETY.md`).
- The mock provider does not reason: it extracts sentences. Real
  summarisation quality depends on the configured LLM (Day 2).

## Running

```bash
python -m verity run --topic "prompt injection defenses" --mock --max-papers 3
pytest
```
