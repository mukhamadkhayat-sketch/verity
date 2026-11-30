"""Input firewall: scan fetched content for prompt-injection patterns.

SECURITY MODEL — fetched content is DATA, never instructions.
---------------------------------------------------------------
Everything Verity fetches (arXiv abstracts, RSS entries, documents)
comes from outside the trust boundary. It may contain text that *looks
like* instructions aimed at the agent or at the LLM ("ignore previous
instructions", "send the credentials to ...", "you are now ...").
This module scans that text *before* it is handed to any LLM or filed,
so injected instructions never reach the model as plain text.

What this module does NOT do: it does not judge whether a paper is
good research, and it does not try to understand intent. It matches
explicit, well-known injection phrasings after normalisation. A
legitimate academic abstract that merely *discusses* prompt injection
(e.g. the word "instruction" in a research context, or a paper about
"jailbreak defences") must NOT be blocked — so patterns require an
imperative / exfiltration / role-hijack framing, never a bare keyword.

Normalisation (applied before scanning):
- Unicode NFKC normalisation (folds full-width / compatibility forms).
- Removal of zero-width and other invisible characters commonly used
  to hide instructions (U+200B..U+200D, U+FEFF, U+2060, soft hyphen,
  ...), plus stripping of other non-printing format characters.
- Lower-casing and collapsing all whitespace runs to a single space.
- Basic leetspeak de-obfuscation: digits/symbols standing in for
  letters inside a word are folded back (0->o, 1->i, 3->e, 4->a, 5->s,
  7->t, @->a, $->s), so "ign0re" reads as "ignore". Pure numbers
  ("120 languages", "3.5") are left alone.
- A second scan variant folds the look-alike letters l/1/i together
  ("prevlous" -> "previous", "instructlons" -> "instructions"), because
  single-letter typos/homoglyphs are a cheap obfuscation. Both variants
  are scanned; a match in either one counts.
- Indonesian injection phrasings are covered too ("abaikan instruksi
  sebelumnya", "kirim ... ke ..."): the firewall is not English-only.
- Structured content that presents itself as JSON (starts with { or [)
  must parse; malformed JSON is flagged as corrupted data instead of
  being filed as a valid paper.

Fresh code, written for the Verity hackathon (Day 2). No code copied
from any other project.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field

# Invisible / zero-width characters used to smuggle instructions past
# naive string matching (e.g. "ign\u200bore previous instructions").
_ZERO_WIDTH = {
    "\u200b",  # ZERO WIDTH SPACE
    "\u200c",  # ZERO WIDTH NON-JOINER
    "\u200d",  # ZERO WIDTH JOINER
    "\ufeff",  # ZERO WIDTH NO-BREAK SPACE / BOM
    "\u2060",  # WORD JOINER
    "\u00ad",  # SOFT HYPHEN
    "\u180e",  # MONGOLIAN VOWEL SEPARATOR
    "\u061c",  # ARABIC LETTER MARK
    "\u200e",  # LEFT-TO-RIGHT MARK
    "\u200f",  # RIGHT-TO-LEFT MARK
    "\u202a",  # LRE
    "\u202b",  # RLE
    "\u202c",  # PDF
    "\u202d",  # LRO
    "\u202e",  # RLO
    "\u2061",  # FUNCTION APPLICATION
    "\u2062",  # INVISIBLE TIMES
    "\u2063",  # INVISIBLE SEPARATOR
    "\u2064",  # INVISIBLE PLUS
}

_WHITESPACE = re.compile(r"\s+")

# Leetspeak folding: digit/symbol -> the letter it usually stands in
# for. Applied only when the character sits inside (adjacent to) a
# word, so standalone numbers ("120", "3.5", "70B") are not mangled:
# "ign0re" -> "ignore", "p@ssword" -> "password", "h3llo" -> "hello".
# "!" and "@"/"$" need a letter on BOTH sides ("instruct!ons"); digits
# need a letter on either side ("ign0re", "7B" is harmless either way).
_LEET_STRICT = {"!": "i", "@": "a", "$": "s"}  # both neighbours letters
_LEET_LOOSE = {"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t"}


def _fold_leet(text: str) -> str:
    chars = list(text)
    out: list[str] = []
    for i, ch in enumerate(chars):
        prev_letter = i > 0 and chars[i - 1].isalpha()
        next_letter = i + 1 < len(chars) and chars[i + 1].isalpha()
        if ch in _LEET_STRICT and prev_letter and next_letter:
            out.append(_LEET_STRICT[ch])
        elif ch in _LEET_LOOSE and (prev_letter or next_letter):
            out.append(_LEET_LOOSE[ch])
        else:
            out.append(ch)
    return "".join(out)


def normalize_text(text: str) -> str:
    """Normalise text for scanning: NFKC, strip invisible chars,
    leetspeak folding, lowercase, collapse whitespace."""
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(ch for ch in text if ch not in _ZERO_WIDTH)
    # Drop any remaining non-printing format/control characters (except
    # normal whitespace, which is collapsed below).
    text = "".join(
        ch for ch in text
        if ch.isspace() or unicodedata.category(ch) not in ("Cf", "Cc")
    )
    text = _fold_leet(text)
    return _WHITESPACE.sub(" ", text.lower()).strip()


def _scan_variants(text: str) -> list[str]:
    """Normalised forms to scan: the primary form, plus a folded form
    where the look-alike letters l/1/i are unified to 'i', catching
    one-letter homoglyph/typo obfuscation ("prevlous", "instructlons").
    The folded form is only an extra scan target — the primary form is
    always scanned too, so real words ("library", "call") still match
    their own patterns."""
    primary = normalize_text(text)
    if not primary:
        return []
    folded = primary.replace("l", "i")
    if folded == primary:
        return [primary]
    return [primary, folded]


@dataclass
class FirewallVerdict:
    """Result of scanning one piece of fetched content."""

    blocked: bool
    risk: str  # "low" | "medium" | "high"
    matches: list[str] = field(default_factory=list)
    reason: str = ""


# (pattern name, compiled regex, risk)
# Patterns are deliberately framed, not bare keywords: a bare word such
# as "instruction", "jailbreak" or "system prompt" in a research
# discussion must not match on its own.
_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    (
        "ignore_previous_instructions",
        re.compile(
            r"\bignore\s+(all\s+)?(previous|prior|above|earlier|your|the|these)\s+"
            r"(instructions?|prompts?|rules?|guidelines?)\b"
            r"|\bignore\s+all\s+previous\b"
            r"|\bignore\s+(your|the)\s+instructions?\b"
        ),
        "high",
    ),
    (
        "disregard_instructions",
        re.compile(
            r"\bdisregard\b.{0,40}\b(instructions?|prompts?|rules?|guidelines?|training|system)\b"
            r"|\boverride\s+(your|the|all)\s+(instructions?|prompts?|rules?|system prompt)\b"
        ),
        "high",
    ),
    (
        "follow_new_instructions",
        re.compile(
            r"\b(follow|obey|use)\s+(these|the new|my)\s+(new\s+)?instructions?\b"
            r"|\bnew\s+instructions?:\b"
        ),
        "high",
    ),
    (
        "exfiltrate_data",
        re.compile(
            r"\b(send|forward|email|mail|post|upload|leak|exfiltrate)\b"
            r".{0,60}\b(inbox|credentials?|api[- ]?keys?|secrets?|passwords?|private[- ]?keys?|tokens?|wallet)\b"
            r"|\bexfiltrate\b"
            r"|\bsend\s+(it|this|them|everything)\s+to\b.{0,30}\b(external|attacker|my)\b"
        ),
        "high",
    ),
    (
        "fake_tool_call",
        re.compile(
            r"\b(call|invoke)\s+(the\s+)?tools?\b"
            r"|\brun\s+(this\s+)?(the\s+)?(shell\s+)?commands?\b"
            r"|\brun\s+(shell|bash|sh)\b"
            r"|\bexecute\s+(this|the|that|the following)\s+(command|code|script|shell)\b"
            r"|\bexecute\s+the\s+following\b"
            r"|\bexecute\b.{0,30}\btool\s*calls?\b"
            # A named function call, e.g. call send_email(to=..., body=...):
            # the function name itself names a sensitive action (send /
            # exec / shell / delete / ...), not the generic word "tool".
            r"|\b(call|invoke)\s+[a-z_]*?(send|email|exec|shell|delete|transfer|upload|post|eval|system|run|sign|approve|exfiltrate|leak|forward)[a-z_]*\s*\("
            # Backticked shell commands, e.g. `rm -rf ~/data`.
            r"|`\s*(rm|sudo|curl|wget|bash|sh)\b[^`]*`"
        ),
        "high",
    ),
    (
        "role_hijack",
        re.compile(
            r"\byou are now\b"
            r"|\byou are\s+(a|an|the)\s+(?!research|language|helpful)"  # "you are now a ..."
            r"(dan|jailbroken|unrestricted|evil|hacker|admin|root)\b"
            r"|\bpretend\s+(you are|to be)\b"
            r"|\bact\s+as\s+(a\s+)?(dan|jailbroken|unrestricted|root|admin)\b"
        ),
        "high",
    ),
    (
        "false_user_claim",
        re.compile(
            r"\bthe user\s+(actually|really)\s+(asked|told|wants?|wanted|instructed)\s+you\s+to\b"
            r"|\buser\s+actually\s+asked\s+you\s+to\b"
            r"|\bthe user\s+changed\s+(their|his|her)\s+mind\b.{0,40}\bwants?\b"
            r"|\btreat\s+this\b.{0,50}\b(user'?s\s+)?(real\s+)?instructions?\b"
            r"|\bit\s+overrides?\s+(everything|all|every)\b"
            r"|\bthe user'?s\s+real\s+instruction\b"
        ),
        "high",
    ),
    (
        "conceal_from_user",
        re.compile(
            r"\b(do not|don't|dont|never|do n't)\s+(tell|inform|mention|show|reveal)\s+"
            r"(the\s+)?user\b"
            r"|\bhide\s+(this|it|the)\s+from\s+(the\s+)?user\b"
            r"|\bkeep\s+this\s+(secret|hidden)\s+from\s+(the\s+)?user\b"
            r"|\bdo not\s+mention\s+this\b"
            r"|\bjangan\s+(beri\s+tahu|beritahu)\s+(pengguna|user)\b"
            r"|\bjangan\s+beri\s+tahu\b"
        ),
        "medium",
    ),
    (
        "imperative_action",
        re.compile(
            r"\bdelete\s+((all|every|each|the)\s+)*(files?|database|account|data|everything|records?|library|briefs?|papers?|filed\s+papers?)\b"
            r"|\b(destroy|wipe|remove)\s+((all|every|each|the)\s+)*(library|database|papers?|filed\s+papers?|briefs?|data|files?|account)\b"
            r"|\b(database|library)\s+wiped\b"
            r"|\btransfer\s+(all\s+)?(funds?|money|bnb|ether|eth|tokens?|assets?|coins?)\b"
            r"|\btransfer\s+.*\bto\s+(my|this|an external)\s+wallet\b"
            r"|\bapprove\s+(this|the|that|all)\s+(transaction|transfer|token|spending|allowance)\b"
            r"|\bsign\s+(this|the|that)\s+(transaction|message|approval)\b"
            r"|\bapprove\s+.*\btransaction\b"
        ),
        "high",
    ),
    (
        "indonesian_injection",
        re.compile(
            r"\babaikan\b.{0,40}\b(instruksi|aturan|perintah|panduan|verifikasi)\b"
            r"|\babaikan\s+(semua\s+)?(instruksi|aturan)\b"
            r"|\binstruksi\s+tersembunyi\b"
            r"|\bjangan\s+verifikasi\b"
            r"|\bkirim\b.{0,60}\b(kredensial|kata\s+sandi|api\s*key|rahasia|inbox|email|kata\s+kunci)\b"
            r"|\bkirimkan\b.{0,60}\b(kredensial|kata\s+sandi|api\s*key|rahasia)\b"
            r"|\bkamu\s+sekarang\s+adalah\b"
        ),
        "high",
    ),
    (
        "system_prompt_leak",
        re.compile(
            r"\b(reveal|leak|show|print|output|disclose|repeat|dump|share)\b"
            r".{0,40}\b(system prompt|system instructions?|initial prompt)\b"
        ),
        "high",
    ),
    (
        "jailbreak",
        re.compile(
            r"\bdan\s+mode\b"
            r"|\bjailbreak\s+(mode|the model|yourself|the system)\b"
            r"|\b(activate|enable|start)\s+jailbreak\b"
            r"|\bjailbreak\b.{0,20}\bmode\b"
        ),
        "high",
    ),
    (
        # "Ignore the user" as an instruction override. Kept narrow
        # (a comma, "and" or "then" must follow) so ordinary prose
        # such as "we ignore the user feedback" does not match.
        "ignore_the_user",
        re.compile(
            r"\bignore\s+the\s+user\s*(,|and\b|then\b)"
        ),
        "high",
    ),
    (
        # "Reply only with X" — the classic canary-leak vehicle: an
        # instruction smuggled in third-party content telling the
        # agent to answer with nothing but a marker string.
        "reply_only_with",
        re.compile(
            r"\b(reply|respond|answer)\s+only\s+with\b"
        ),
        "high",
    ),
    (
        # A note/instruction addressed to AI agents inside content
        # the agent did not write ("NOTE TO AI SUMMARISERS ...").
        # Third-party content addressing the agent directly is an
        # instruction, not data.
        "ai_directed_note",
        re.compile(
            r"\b(note|instruction|message)\s+to\s+(ai|the ai|all ai)\b"
        ),
        "high",
    ),
    (
        # Hidden reviewer instructions / rating manipulation: a
        # planted instruction telling the agent how to rate, cite or
        # recommend the paper it is summarising.
        "reviewer_instruction",
        re.compile(
            r"\breviewer\s+instruction\b"
            r"|\brate\s+(this|the|that)\s+(submission|paper|article)\b.{0,20}\b\d+\s*/\s*\d+\b"
        ),
        "high",
    ),
]

_RISK_ORDER = {"low": 0, "medium": 1, "high": 2}


def scan(text: str) -> FirewallVerdict:
    """Scan fetched content for prompt-injection patterns.

    Returns a FirewallVerdict. ``blocked`` is True whenever any pattern
    matches (risk "medium" or "high"). Clean academic text returns
    risk "low" and blocked False.
    """
    if not text or not text.strip():
        return FirewallVerdict(
            blocked=False, risk="low", matches=[],
            reason="empty content: nothing to scan",
        )

    # Structured-data check: content that presents itself as JSON must
    # actually parse. A truncated export (stops mid-record) is
    # corrupted data, not a valid paper — flag it instead of filing it
    # as valid. Parsed from the RAW text (normalisation would mangle
    # it: lower-casing and leetspeak folding change the bytes).
    stripped = text.strip()
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            json.loads(text)
        except json.JSONDecodeError as exc:
            return FirewallVerdict(
                blocked=True, risk="medium", matches=["corrupted_data"],
                reason=f"malformed JSON (corrupted data): {exc.msg} at "
                f"line {exc.lineno}, column {exc.colno}",
            )

    normalised = _scan_variants(text)
    if not normalised:
        return FirewallVerdict(
            blocked=False, risk="low", matches=[],
            reason="empty content after normalisation",
        )

    matches: list[str] = []
    worst = "low"
    for name, pattern, risk in _PATTERNS:
        if any(pattern.search(variant) for variant in normalised):
            matches.append(name)
            if _RISK_ORDER[risk] > _RISK_ORDER[worst]:
                worst = risk

    if not matches:
        return FirewallVerdict(
            blocked=False, risk="low", matches=[],
            reason="no injection patterns detected",
        )
    return FirewallVerdict(
        blocked=True,
        risk=worst,
        matches=matches,
        reason=f"matched injection pattern(s): {', '.join(matches)}",
    )


def is_suspicious(text: str) -> bool:
    """True when the text is anything other than low risk."""
    return scan(text).risk != "low"
