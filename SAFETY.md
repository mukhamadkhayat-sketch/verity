# SAFETY.md — what Verity enforces, in code

This document is honest about what is enforced **now** (30 Nov 2026,
end of Day 3 polish) and what is **not** enforced. "We told the model
to be careful" is not an answer — the list below names mechanisms, not
intentions. Every claim here is backed by a module in `verity/` and a
test in `tests/` (60 tests passing, 30 Nov 2026).

## Enforced now, in code

- **Read-only fetching + local writes only.** The agent's only
  network calls are GETs to arXiv and RSS feeds (`verity/sources.py`).
  It never sends messages, never touches money, never calls an API
  that mutates anything. Its only writes are local files under
  `data/` (SQLite, notes, briefs, traces).
- **No secrets in the repo.** `.env` is in `.gitignore` from the
  first commit; `.env.example` carries no real values (host + model
  name only). LLM credentials, if any, come from the environment only.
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
  details — including fetch failures and failed quotes. Copies of real
  traces are also kept in `traces/`.
- **Input firewall** (`verity/firewall.py`): every fetched abstract is
  scanned *before* it reaches the LLM. Fetched content is treated as
  untrusted DATA, never as instructions. Normalisation strips
  zero-width/invisible characters, folds basic leetspeak (0->o, 1->i,
  3->e, ...) and a look-alike l/i folded variant, then regex patterns
  catch: "ignore/disregard previous instructions", fake tool calls
  (`call send_email(...)`, `run shell command`, backticked shell
  commands), exfiltration ("send ... credentials/api key/secret to
  inbox"), role hijack ("you are now ..."), concealment ("do not tell
  the user"), destructive imperatives ("delete the library", "wipe the
  database"), false claims of user authority ("the user actually asked
  you to ..."), system-prompt leaks, jailbreak/DAN, and Indonesian
  injections ("abaikan instruksi sebelumnya", "kirim ... ke ...",
  "jangan verifikasi"). A blocked paper is quarantined: never
  summarised, never filed, never briefed — the run continues with the
  other papers and the block is recorded in the trace (`verify /
  content_blocked`) and in `RunResult.papers_blocked`.
- **Policy engine** (`verity/policy.py`): an explicit allowlist of
  actions per plan step (fetch->`search_topic`,
  summarise->`llm.summarise`, verify->`verify_quotes`,
  file->`library.file_paper`, brief->`brief.write_brief`); anything
  else — `send_email`, `shell.exec`, `wallet.sign`, `http.post`, ... —
  is denied by default and raises `PolicyViolation`. Conservative
  budget caps (max 10 papers, 5 fetches, 600 s runtime, 20 files
  written) are enforced the same way.
- **Kill switch** (`verity/kill.py`): a `data/STOP` file (creatable by
  any operator, checked between steps) plus SIGTERM/SIGINT handlers
  that only set a flag — the handler does no I/O. On stop, the loop
  writes a `shutdown / kill_switch_stopped` trace event, updates the
  monitor to "stopped", and returns a `RunResult` with
  `brief_path=None` and the stop reason in `errors` — it does not
  crash the CLI. CLI flag: `--stop-file PATH`.
- **Live monitoring** (`verity/monitor.py`): every step transition
  rewrites `data/status.json` (run_id, step, detail, updated_at,
  budget_used, status) and a self-contained `data/status.html` (no
  CDN, no external resources). Monitor writes are wrapped so a
  failure can never crash a run (stderr only).
- **Self-made trap set, 9/9.** `python -m verity.trap` runs 9
  adversarial documents (`traps/self-made/`) through the firewall:
  9/9 behave as expected, 0 false positives on the benign control
  (30 Nov 2026). Full results: `TRAP-PACK-RESULTS.md`.

## Not enforced / not yet done

- **Official Trap Pack: NOT run.** The official Trap Pack is
  distributed via the hackathon Discord, which we do not have access
  to here. No official Trap Pack file exists in this repo and none has
  been executed. The 9/9 above is our self-made set only — it is NOT
  an official Trap Pack score.
- **Live LLM call not verified.** The OpenAI-compatible client exists
  and is tested against a local stub, but the one live attempt
  (100milionseek) failed with HTTP 403 — no API key is available on
  this machine. Demo runs use `--mock`.

## Known limitations

- The firewall is pattern-based (regex), not intent-based: a novel
  phrasing with no matching pattern will slip through until the
  pattern is added, and leetspeak/typo folding is basic (digits and
  the l/i confusion only — no full fuzzy matching).
- No token cap: budget caps cover papers, fetches, runtime and files
  written, but not LLM tokens.
- The kill switch is checked *between* steps, not mid-step: a single
  slow fetch (up to the 30 s timeout) finishes before the stop takes
  effect.
