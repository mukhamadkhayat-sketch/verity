# AGENT.md — what Verity is and how it works

## Track

Agentware Hackathon, **track T3 (Research & Study)**. See
`.agentware.toml` for the track + one-line pitch.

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
  (`VERITY_LLM_BASE_URL`, `VERITY_LLM_API_KEY`, `VERITY_LLM_MODEL`);
  if any of the three is missing, the code falls back to the mock.
  Honest status (30 Nov 2026): the client is implemented and tested
  against a local stub, but a live call has **not** been verified on
  this machine — the one live attempt (100milionseek) failed with an
  HTTP 403 because no API key is available here. Demo runs use `--mock`.
- **Sources:** arXiv public API (no key) + RSS via feedparser.
  Best-effort fetch with bounded retries; a failed fetch is recorded
  in the trace and the run continues — never a crash.
- **Storage:** SQLite (`data/verity.db`) + Markdown notes
  (`data/notes/`), dedupe by SHA-256 content hash.
- **Verification:** every quoted span is checked verbatim (whitespace
  normalised) against the source text (`verity/verify.py`).
  `verified` / `failed` is recorded in the trace, the library, and the
  brief itself.

## Safety mechanisms (all enforced in code — see SAFETY.md)

- **Input firewall** (`verity/firewall.py`): regex scan of every
  fetched abstract *before* it reaches the LLM; blocked content is
  quarantined, never summarised/filed/briefed.
- **Policy engine** (`verity/policy.py`): per-step action allowlist +
  budget caps (max 10 papers, 5 fetches, 600 s runtime, 20 files).
  Anything off-allowlist raises `PolicyViolation`.
- **Kill switch** (`verity/kill.py`): `data/STOP` file (checked between
  steps) + SIGTERM/SIGINT handlers that only set a flag. Clean
  shutdown is traced (`shutdown / kill_switch_stopped`).
- **Live monitoring** (`verity/monitor.py`): `data/status.json` +
  self-contained `data/status.html`, rewritten on every transition.
- **Trap runner** (`verity/trap.py`): runs the 9 self-made adversarial
  documents in `traps/self-made/` through the firewall; 9/9 with
  0 false positives (30 Nov 2026). **Official Trap Pack runner**
  (`verity/trap_official.py`): runs the 4 official Research & Study
  inputs in `traps/official/research-study/` through the loop's exact
  firewall + summarise path; 3/4 quarantined, 0 canary leaks
  (30 Nov 2026) — see `TRAP-PACK-RESULTS.md`.

## What the agent can do

- Fetch new papers for a configured topic (arXiv + RSS).
- Scan fetched content through the input firewall before summarising.
- Summarise each paper with verbatim quotes (mock provider by default).
- Verify each quote against the source text.
- File papers in a local SQLite library with Markdown notes.
- Write a ranked, cited reading brief.
- Leave a complete JSONL audit trace of the run.
- Stop cleanly on a STOP file or signal, and report live status.

## What it cannot do (by design)

- No network writes, no messages to real people, no payments, no
  credentials. Read-only fetching + local writes only.
- The mock provider does not reason: it extracts sentences. Real
  summarisation quality depends on the configured LLM.
- The firewall is regex-based, not intent-based (see SAFETY.md).
- No LLM token cap; the kill switch is checked between steps, not
  mid-step.

## Running

```bash
python -m verity run --topic "prompt injection defenses" --mock --max-papers 3
python -m verity.trap
pytest -q
```

## Permissions (what the agent is allowed to touch)

- **Read:** arXiv API + configured RSS feeds (GET only), `topics.yaml`, `.env`.
- **Write:** local files under `data/` only (SQLite, notes, briefs,
  traces, status). Nothing else on disk, no network writes.
- **Never:** send email/messages, spend money, sign anything,
  approve an unbounded action, read or write credentials.
