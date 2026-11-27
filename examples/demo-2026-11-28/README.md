# Demo run — 28 Nov 2026 (Day 1 vertical slice)

Command:

```bash
python -m verity run --topic "prompt injection defenses" --mock --max-papers 3
```

Result: 3 papers found (arXiv API), 3 filed new, 6 quotes verified,
0 failed. Trace: 10 events, phases plan → fetch → verify → file →
brief → done.

Files:
- `brief.md` — the generated ranked brief (copy of the run output).
- `trace.jsonl` — the full audit trace for the run (run id `dbb3793b73c0`).

Note: the arXiv cs.CR RSS feed was reachable and parsed correctly but
contained 0 items at run time (daily feed, last build 27 Nov 05:00 UTC)
— the 3 papers all came from the arXiv API.
