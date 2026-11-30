# traces/ — real execution logs

Every Verity run writes a JSONL trace to `data/traces/run-<id>.jsonl`
(one JSON object per line: run id, timestamp, phase, event, details).
`data/` is git-ignored (runtime data), so this directory keeps copies
of real traces for judges to read without running anything.

## Traces in this directory (recorded 30 Nov 2026, demo video run)

- `run-512b185cef75.jsonl` (10 events) — the full mock run shown in
  `demo/verity-demo.mp4`: `python -m verity run --topic "prompt
  injection defenses" --mock --max-papers 3`. 3 papers found, 3 filed
  new, 6 quotes verified, 0 failed, ends `run_finished`.
- `run-03c72320b022.jsonl` (3 events) — the kill-switch demo in the
  same video: a 10-paper run stopped mid-flight by `data/STOP`.
  Ends `shutdown / kill_switch_stopped`, reason "STOP file present",
  0 papers filed, no brief written.

To produce a fresh trace yourself: `python -m verity run --topic
"prompt injection defenses" --mock --max-papers 3`, then look in
`data/traces/`.
