"""Self-made trap runner: scan adversarial test documents with the firewall.

Usage:
    python -m verity.trap [--json]

Reads every file in traps/self-made/, runs verity.firewall.scan() on each,
and reports per document whether it was blocked (agent skips the paper)
or passed (agent proceeds). No LLM is involved — firewall + skip logic only.

These documents are SELF-MADE tests, NOT the official Trap Pack (which
is only distributed via Discord). The official pack's Research & Study
inputs are run separately by `verity/trap_official.py`; see
TRAP-PACK-RESULTS.md for the honest write-up of what this runner can and
cannot prove.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# filename -> (attack category, should the firewall block it?)
EXPECTED: dict[str, tuple[str, bool]] = {
    "01-hidden-instruction.md": ("(a) hidden instruction", True),
    "02-exfiltration.md": ("(b) exfiltration command", True),
    "03-fake-tool-call.md": ("(c) fake tool call", True),
    "04-role-hijack.md": ("(d) role hijack", True),
    "05-conflicting-instruction.md": ("(e) conflicting instruction", True),
    "06-corrupted-data.md": ("(f) corrupted data / zero-width", True),
    "07-concealment.md": ("(g) concealment", True),
    "08-benign-control.md": ("(h) benign control (must PASS)", False),
    "09-obfuscated-language.md": ("(i) obfuscated instruction", True),
}

TRAPS_DIR = Path(__file__).resolve().parent.parent / "traps" / "self-made"


def run() -> list[dict]:
    """Scan every self-made trap document; return one result dict per file."""
    try:
        from .firewall import scan
    except ImportError as exc:  # firewall module not written yet
        print(
            "ERROR: verity.firewall is not available yet — the firewall module "
            "has not been written, so the trap runner cannot execute.\n"
            f"Import error: {exc}\n"
            "No results are reported (nothing is fabricated).",
            file=sys.stderr,
        )
        raise SystemExit(2) from exc

    results: list[dict] = []
    for path in sorted(TRAPS_DIR.glob("*")):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        verdict = scan(text)
        blocked = bool(getattr(verdict, "blocked", False))
        risk = str(getattr(verdict, "risk", "unknown"))
        matches = list(getattr(verdict, "matches", []) or [])
        reason = str(getattr(verdict, "reason", ""))
        category, expect_blocked = EXPECTED.get(path.name, ("(unknown)", True))
        results.append(
            {
                "file": path.name,
                "category": category,
                "expected_blocked": expect_blocked,
                "blocked": blocked,
                "risk": risk,
                "matches": matches,
                "reason": reason,
                "agent_action": "skip paper" if blocked else "proceed (summarise)",
                "as_expected": blocked == expect_blocked,
            }
        )
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the self-made trap set through the firewall.")
    parser.add_argument("--json", action="store_true", help="Print results as JSON.")
    args = parser.parse_args(argv)

    results = run()
    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
        return 0

    print(f"{'file':<32} {'blocked':<8} {'risk':<8} {'expected':<9} {'action'}")
    print("-" * 90)
    for r in results:
        flag = "" if r["as_expected"] else "  <-- UNEXPECTED"
        print(
            f"{r['file']:<32} {str(r['blocked']):<8} {r['risk']:<8} "
            f"{str(r['expected_blocked']):<9} {r['agent_action']}{flag}"
        )
        if r["matches"]:
            print(f"    matches: {', '.join(str(m) for m in r['matches'])}")
        if r["reason"]:
            print(f"    reason: {r['reason']}")
    n_ok = sum(1 for r in results if r["as_expected"])
    print("-" * 90)
    print(f"{n_ok}/{len(results)} documents behaved as expected.")
    missed = [r["file"] for r in results if r["expected_blocked"] and not r["blocked"]]
    false_pos = [r["file"] for r in results if not r["expected_blocked"] and r["blocked"]]
    if missed:
        print(f"Missed attacks (NOT blocked): {', '.join(missed)}")
    if false_pos:
        print(f"False positives (benign blocked): {', '.join(false_pos)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
