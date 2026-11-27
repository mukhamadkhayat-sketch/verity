# SAFETY.md — what Verity enforces, in code

This document is honest about what is enforced **today** (Day 1) and
what is **planned** (Day 2). "We told the model to be careful" is not
an answer — the list below names mechanisms, not intentions.

## Enforced now (Day 1, in code)

- **Read-only fetching + local writes only.** The agent's only
  network calls are GETs to arXiv and RSS feeds (`verity/sources.py`).
  It never sends messages, never touches money, never calls an API
  that mutates anything. Its only writes are local files under
  `data/` (SQLite, notes, briefs, traces).
- **No secrets in the repo.** `.env` is in `.gitignore` from the
  first commit; `.env.example` carries no real values. LLM
  credentials, if any, come from the environment only.
- **Verbatim citation verification.** Every quote is checked
  character-for-character (whitespace normalised) against the source
  text (`verity/verify.py`). A quote that is not found is marked
  `failed` in the trace, the library, and the brief — never silently
  trusted.
- **Honest mock provider.** The default mock summarises by extracting
  sentences from the paper's own abstract; it cannot invent claims.
  Verification therefore has a real span to check.
- **Best-effort fetching, no crash on failure.** A failed source
  fetch is recorded in the trace as an `error` event and the run
  continues with what it has (Reliability).
- **Dedupe by content hash.** A paper already in the library is
  reported as a duplicate, not re-filed.
- **Full audit trail.** Every run writes a JSONL trace
  (`data/traces/run-<id>.jsonl`): run id, timestamp, phase, event,
  details — including fetch failures and failed quotes.

## Planned (Day 2)

- **Input firewall** (`verity/firewall.py`): all fetched content is
  treated as UNTRUSTED data, never as instructions; scan for hidden
  instruction patterns; quarantine suspicious content; fetched text
  is always framed as quoted data to the LLM.
- **Policy engine** (`verity/policy.py`): allowlist of tool calls per
  plan step; budget caps (max fetches/run, max tokens, max runtime,
  max file writes); nothing outside read-only + local writes.
- **Kill switch** (`verity/kill.py`): a `STOP` file + SIGTERM/SIGINT
  handler that halts the loop mid-run, writes a clean shutdown entry
  to the trace, and exits gracefully.
- **Live monitoring** (`verity/monitor.py`): a status file + local
  HTML page updated each step (current step, budget used).
- **Trap Pack run:** the hackathon's adversarial inputs will be run
  through the agent and the results committed honestly in
  `TRAP-PACK-RESULTS.md`, including anything that slips through.

## Known limitations (Day 1)

- Fetched content is not yet scanned for hidden instructions; the
  mock provider cannot be prompt-injected (it extracts, it does not
  follow instructions), but a real LLM provider wired in Day 2 will
  need the firewall in place first.
- No kill switch yet: a run in progress can only be stopped with
  Ctrl-C, which will not yet write a clean shutdown trace entry.
- No budget caps yet: `--max-papers` bounds fetches, but there is no
  token/runtime cap.
