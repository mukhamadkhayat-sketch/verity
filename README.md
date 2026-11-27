# Verity — research watchdog that verifies before it files

Verity watches research sources for a topic you choose, fetches new
papers, summarises them with citations, **verifies every citation
verbatim against the source text**, files them in a local library, and
writes a ranked reading brief — leaving a full JSONL audit trace of
every run.

Built for the **Agentware Hackathon** (track T3, Research & Study).
All code was written fresh inside the 72-hour event window.

## Quick start (< 15 minutes, $0, no key needed)

```bash
git clone https://github.com/mukhamadkhayat-sketch/verity.git
cd verity
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m verity run --topic "prompt injection defenses" --mock --max-papers 3
```

That one command runs the whole loop: plan → fetch (arXiv + RSS) →
verify → file → brief. Output lands in `data/`:

- `data/briefs/brief-<date>-prompt-injection-defenses.md` — the ranked brief
- `data/traces/run-<id>.jsonl` — the audit trace (one JSON object per line)
- `data/verity.db` — SQLite library (dedupe by content hash)
- `data/notes/<paper>.md` — one Markdown note per filed paper

Re-run the same topic and papers already in the library are reported
as duplicates, not re-filed.

## Mock provider (default) vs a real LLM

`--mock` uses the built-in extractive mock provider: it summarises by
taking sentences verbatim from each paper's own abstract, so every
quote it emits is a real span of the source text — citation
verification is meaningful, not theatre. No key, no cost, no network
beyond arXiv/RSS.

For a real LLM, copy `.env.example` to `.env` and set an
OpenAI-compatible endpoint (any provider with a `/v1/chat/completions`
endpoint), then run without `--mock`:

```bash
cp .env.example .env   # then fill in your own values
python -m verity run --topic "prompt injection defenses" --max-papers 3
```

Never commit `.env` — it is git-ignored from the first commit.

## Topics

Edit `topics.yaml` to add topics (name, arXiv query, RSS feeds), then
run them by name. Ad-hoc topics also work: the name is used as the
arXiv query.

## Tests

```bash
pytest
```

## Project layout

```
verity/
  config.py    # topics.yaml + .env
  sources.py   # arXiv API (no key) + RSS
  llm.py       # OpenAI-compatible provider + honest mock
  verify.py    # verbatim citation verification
  loop.py      # state machine: plan → act → verify → file → brief
  library.py   # SQLite + Markdown notes, dedupe by content hash
  brief.py     # ranked, cited brief generator
  trace.py     # JSONL audit trace
  main.py      # CLI
tests/         # pytest
examples/demo-2026-11-28/   # first demo run output (brief + trace)
```

Day 2 (planned): real LLM wiring, input firewall, policy engine,
kill switch, live monitoring, Trap Pack run. See `SAFETY.md` for what
is enforced today vs what is planned.

## License

MIT — see `LICENSE`.
