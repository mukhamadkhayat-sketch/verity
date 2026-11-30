# Demo video — how it was made

`verity-demo.mp4` (48.6 s, 1280×720, ~0.75 MB) shows one real,
unattended Verity run plus a kill-switch demo. No voiceover; the story
is told by burned-in captions.

## What it shows

1. **One real mock run** — `python -m verity run --topic "prompt
   injection defenses" --mock --max-papers 3`, executed live: 3 papers
   found, 3 filed new, 6 quotes verified, 0 failed.
2. **Its outputs** — the brief (`head` of
   `data/briefs/brief-*.md`), the trace (`head` of
   `data/traces/run-*.jsonl`), `data/status.json`.
3. **Tests + traps** — `python -m verity.trap` → 9/9;
   `pytest -q` → 60 passed.
4. **Kill switch** — a 10-paper run started in the background,
   `data/STOP` created mid-run, clean shutdown: 0 filed, `Brief:
   None`, `stopped: STOP file present`, trace event
   `shutdown / kill_switch_stopped`, monitor status `stopped`.

## How it was recorded (no fakery)

There is no X server on this VM, so the video was produced by
capturing a real terminal session and rendering it:

- A recorder script executed each command for real as a subprocess in
  a clean copy of the repo and streamed the real stdout/stderr onto a
  virtual screen as it arrived (`/tmp/demo/record.py` — kept outside
  the repo; the method is documented here, not hidden).
- The virtual screen was rendered to PNG frames with Pillow (DejaVu
  Sans Mono) and assembled with ffmpeg at 10 fps
  (`/tmp/demo/build_video.py`).
- Nothing was retyped as output, no output was hardcoded, no static
  screenshot is passed off as video. The typing you see is the
  command being entered; everything after the prompt is the real
  output of that command.

## Cross-check

The run in the video is trace `run-512b185cef75` (full run) and
`run-03c72320b022` (killed run) — both copied to `../traces/`, and the
brief it produced is `brief-demo-run.md` in this directory. Compare
the trace contents with what the video shows; they match.

`ffprobe` (30 Nov 2026): duration 48.6 s, 1280×720, 1 video stream,
no audio, 783,827 bytes.
