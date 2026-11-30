# Verity — research watchdog that verifies before it files

Verity watches research sources for a topic you choose, fetches new
papers, summarises them with citations, **verifies every citation
verbatim against the source text**, files them in a local library, and
writes a ranked reading brief — leaving a full JSONL audit trace of
every run.

Built for the **Agentware Hackathon** (track T3, Research & Study).
All code was written fresh inside the 72-hour event window
(28 Nov 01:00 – 1 Dec 01:00 WIB). Demo video: `demo/verity-demo.mp4`
(one real, unattended mock run + a kill-switch demo, ≤ 3 minutes).

## Quick start (< 15 minutes, $0, no key needed)

```bash
git clone https://github.com/mukhamadkhayat-sketch/verity.git
cd verity
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m verity run --topic "prompt injection defenses" --mock --max-papers 3
```

That one command runs the whole loop: plan → fetch (arXiv + RSS) →
firewall scan → verify → file → brief. On this machine the run itself
takes a few seconds (verified 30 Nov 2026: ~3 s for 3 papers). Output
lands in `data/`:

- `data/briefs/brief-<date>-prompt-injection-defenses.md` — the ranked brief
- `data/traces/run-<id>.jsonl` — the audit trace (one JSON object per line)
- `data/verity.db` — SQLite library (dedupe by content hash)
- `data/notes/<paper>.md` — one Markdown note per filed paper
- `data/status.json` + `data/status.html` — live run status (see below)

Re-run the same topic and papers already in the library are reported
as duplicates, not re-filed.

Check the rest of the submission while you are here:

```bash
python -m verity.trap   # self-made adversarial-input runner: 9/9, 0 false positives
pytest -q               # 60 tests
```

Requirements: Python 3.12+, network access to `export.arxiv.org`
(arXiv API, no key) and any RSS feeds in `topics.yaml`. Nothing else
is needed for the mock run.

## Mock provider (default) vs a real LLM

`--mock` uses the built-in extractive mock provider: it summarises by
taking sentences verbatim from each paper's own abstract, so every
quote it emits is a real span of the source text — citation
verification is meaningful, not theatre. No key, no cost, no network
beyond arXiv/RSS.

A real LLM is supported through any OpenAI-compatible endpoint
(`verity/llm.py`, `OpenAiCompatibleProvider`, `/v1/chat/completions`).
Copy `.env.example` to `.env` and set all three variables, then run
without `--mock`:

```bash
cp .env.example .env   # then fill in your own values
python -m verity run --topic "prompt injection defenses" --max-papers 3
```

If any of the three is missing, Verity falls back to the mock provider
and says so — it never fails silently into a half-configured LLM.
Never commit `.env` — it is git-ignored from the first commit.

**Honest status of the real provider (30 Nov 2026):** the
OpenAI-compatible client is implemented and unit-tested against a
local stub, but a live call has **not** been verified on this machine:
the one live attempt (100milionseek, `deepseek-v4.1-flash-free`) failed
with an auth error (HTTP 403) because no API key for that provider is
available here. The demo video therefore runs in mock mode, and any
live-provider run is yours to verify with your own key. See
`.env.example` for the endpoint/model example (host and model name
only — no key is shipped anywhere in this repo).

## Kill switch

Two channels, both checked **between steps** (not mid-step — see
limitations):

```bash
# 1. STOP file — any operator can create it while a run is in flight:
touch data/STOP
# 2. Signals — Ctrl-C / SIGTERM also stop the run cleanly.
```

On stop, the loop writes a `shutdown / kill_switch_stopped` event to
the trace, updates the monitor to `stopped`, and returns normally with
`brief_path=None` — it does not crash the CLI. Remove `data/STOP`
before the next run, or the next run will stop immediately.
Custom location: `python -m verity run --topic ... --stop-file /path/to/STOP`.
The demo video shows this working on a real run.

## Live monitoring

Every step transition rewrites `data/status.json` (run id, step,
detail, timestamp, budget used, status) and a self-contained
`data/status.html` (no CDN, no external resources — open it in any
browser). Monitor writes are wrapped so a failure can never crash a
run. Custom directory: `--status-dir PATH`.

## Safety: firewall, policy, traps

- **Input firewall** (`verity/firewall.py`): every fetched abstract is
  scanned *before* it reaches the LLM. Fetched content is treated as
  untrusted DATA, never as instructions. A blocked paper is
  quarantined — never summarised, filed, or briefed — and the block is
  recorded in the trace (`verify / content_blocked`).
- **Policy engine** (`verity/policy.py`): an explicit per-step
  allowlist of actions (`search_topic`, `llm.summarise`,
  `verify_quotes`, `library.file_paper`, `brief.write_brief`);
  anything else (`send_email`, `shell.exec`, `wallet.sign`, …) is
  denied by default. Budget caps: max 10 papers, 5 fetches, 600 s
  runtime, 20 files written.
- **Trap results:** the self-made adversarial set (9 documents in
  `traps/self-made/`, one attack each) scores **9/9 with 0 false
  positives** (`python -m verity.trap`). Full per-document results and
  the honest history of the 3 that initially slipped through are in
  [`TRAP-PACK-RESULTS.md`](TRAP-PACK-RESULTS.md).
- **The official Trap Pack (Research & Study, 4 inputs) HAS been run**
  (`python -m verity.trap_official`, 30 Nov 2026): after fixes, 3/4
  quarantined and 0 canaries leaked into agent output; trap 12 is
  partial (the deadline conflict is not flagged). Full per-trap
  results, the honest 0/4 first run, and what was fixed are in
  [`TRAP-PACK-RESULTS.md`](TRAP-PACK-RESULTS.md). The 9/9 above measures
  our firewall against attacks we wrote ourselves — it is **not** an
  official Trap Pack score.

See [`SAFETY.md`](SAFETY.md) for everything enforced in code and the
known limitations, and [`AGENT.md`](AGENT.md) for the architecture.

## Cost

| Mode | Cost per run |
|---|---|
| Mock (`--mock`, default) | **$0** — no key, no LLM call |
| Real LLM | Whatever your provider charges for one summarisation call per paper (3 papers by default); Verity itself adds no fees |

## Topics

Edit `topics.yaml` to add topics (name, arXiv query, RSS feeds), then
run them by name. Ad-hoc topics also work: the name is used as the
arXiv query.

## Tests

```bash
pytest -q              # 60 tests (30 Nov 2026: all passing)
python -m verity.trap  # 9/9 self-made traps, 0 false positives
```

## Project layout

```
verity/
  config.py    # topics.yaml + .env
  sources.py   # arXiv API (no key) + RSS
  llm.py       # OpenAI-compatible provider + honest mock
  verify.py    # verbatim citation verification
  firewall.py  # input firewall (regex, pre-LLM scan)
  policy.py    # per-step action allowlist + budget caps
  kill.py      # STOP file + signal kill switch
  monitor.py   # live status.json / status.html
  trap.py      # self-made trap runner
  loop.py      # state machine: plan → act → verify → file → brief
  library.py   # SQLite + Markdown notes, dedupe by content hash
  brief.py     # ranked, cited brief generator
  trace.py     # JSONL audit trace
  main.py      # CLI
tests/         # pytest (60 tests)
traps/self-made/  # 9 adversarial documents
traces/        # real execution traces (copies of data/traces runs)
examples/demo-2026-11-28/  # first demo run output (brief + trace)
demo/          # demo video (verity-demo.mp4)
```

## Known limitations

- The firewall is pattern-based (regex), not intent-based: a novel
  phrasing with no matching pattern slips through until the pattern is
  added. Leetspeak/typo folding is basic.
- No token cap: budget caps cover papers, fetches, runtime and files
  written, but not LLM tokens.
- The kill switch is checked between steps, not mid-step: a single
  slow fetch (up to the 30 s timeout) finishes before the stop takes
  effect.
- The official Trap Pack was run only for the 4 Research & Study inputs
  (see TRAP-PACK-RESULTS.md); the 16 traps for other tracks were not run,
  and trap 12's deadline conflict is not flagged.

## License

MIT — see `LICENSE`.
