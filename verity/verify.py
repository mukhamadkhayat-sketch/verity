"""Citation verification: is a quoted span really in the source text?

A claim is `verified` only when its quote appears verbatim in the source
text after whitespace normalisation. Anything else is `failed` and is
flagged in the brief — never silently trusted. This is the core of
Verity: verify before filing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_WHITESPACE = re.compile(r"\s+")


def normalise(text: str) -> str:
    """Collapse all whitespace runs to a single space and strip."""
    return _WHITESPACE.sub(" ", text).strip()


@dataclass
class QuoteCheck:
    quote: str
    status: str  # "verified" | "failed"
    source_id: str


def verify_quote(quote: str, source_text: str, source_id: str = "") -> QuoteCheck:
    """Check one quote span against one source text."""
    quote_norm = normalise(quote)
    source_norm = normalise(source_text)
    if quote_norm and quote_norm in source_norm:
        return QuoteCheck(quote=quote, status="verified", source_id=source_id)
    return QuoteCheck(quote=quote, status="failed", source_id=source_id)


def verify_quotes(quotes: list[str], source_text: str, source_id: str = "") -> list[QuoteCheck]:
    return [verify_quote(q, source_text, source_id) for q in quotes]
