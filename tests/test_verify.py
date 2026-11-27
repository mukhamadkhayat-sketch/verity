"""Unit tests for citation verification (verity/verify.py)."""

from verity.verify import normalise, verify_quote, verify_quotes

SOURCE = (
    "Prompt injection attacks embed malicious instructions in untrusted "
    "content. Defenses must treat external content as data, not as "
    "instructions from the user."
)


def test_quote_present_verbatim_is_verified():
    check = verify_quote(
        "Defenses must treat external content as data, not as instructions from the user.",
        SOURCE,
        source_id="test:1",
    )
    assert check.status == "verified"


def test_quote_with_different_whitespace_is_verified():
    check = verify_quote(
        "Prompt injection attacks embed\nmalicious   instructions in untrusted content.",
        SOURCE,
    )
    assert check.status == "verified"


def test_quote_not_in_source_is_failed():
    check = verify_quote(
        "This claim was never written in the source text at all.",
        SOURCE,
    )
    assert check.status == "failed"


def test_partially_matching_quote_is_failed():
    # A quote that changes even one word must not verify.
    check = verify_quote(
        "Prompt injection attacks embed malicious instructions in trusted content.",
        SOURCE,
    )
    assert check.status == "failed"


def test_empty_quote_is_failed():
    assert verify_quote("", SOURCE).status == "failed"
    assert verify_quote("   ", SOURCE).status == "failed"


def test_verify_quotes_batch():
    checks = verify_quotes(
        [
            "Prompt injection attacks embed malicious instructions in untrusted content.",
            "A sentence that does not exist anywhere.",
        ],
        SOURCE,
    )
    assert [c.status for c in checks] == ["verified", "failed"]


def test_normalise_collapses_whitespace():
    assert normalise("a\n  b\t c") == "a b c"
