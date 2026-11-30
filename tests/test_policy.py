"""Tests for the policy engine (verity/policy.py)."""

import pytest

from verity.policy import Budget, Policy, PolicyViolation


def test_allowed_actions_pass():
    policy = Policy()
    assert policy.check("search_topic", "fetch") is True
    assert policy.check("llm.summarise", "summarise") is True
    assert policy.check("verify_quotes", "verify") is True
    assert policy.check("library.file_paper", "file") is True
    assert policy.check("brief.write_brief", "brief") is True
    assert policy.check("brief.write_brief", "file") is True


def test_enforce_allows_legal_actions():
    policy = Policy()
    policy.enforce("search_topic", "fetch")  # must not raise
    policy.enforce("verify_quotes", "verify")


def test_wrong_step_rejected():
    policy = Policy()
    assert policy.check("search_topic", "verify") is False
    assert policy.check("llm.summarise", "fetch") is False
    assert policy.check("verify_quotes", "file") is False
    with pytest.raises(PolicyViolation):
        policy.enforce("search_topic", "verify")


def test_unknown_step_rejected():
    policy = Policy()
    assert policy.check("search_topic", "exfiltrate") is False
    with pytest.raises(PolicyViolation):
        policy.enforce("search_topic", "exfiltrate")


def test_denylisted_actions_always_rejected():
    policy = Policy()
    for action in ("send_email", "shell.exec", "wallet.sign", "http.post"):
        for step in ("plan", "fetch", "summarise", "verify", "file", "brief", "done"):
            assert policy.check(action, step) is False, (action, step)
        with pytest.raises(PolicyViolation):
            policy.enforce(action, "fetch")


def test_unknown_action_rejected():
    policy = Policy()
    assert policy.check("delete_everything", "file") is False
    with pytest.raises(PolicyViolation):
        policy.enforce("delete_everything", "file")


def test_runtime_budget_exceeded():
    budget = Budget(max_runtime_seconds=10.0)
    budget.check_runtime(9.9)  # under: fine
    with pytest.raises(PolicyViolation):
        budget.check_runtime(10.1)


def test_files_budget_exceeded():
    budget = Budget(max_files_written=2)
    budget.check_files(2)  # at the cap: fine
    with pytest.raises(PolicyViolation):
        budget.check_files(3)


def test_papers_and_fetches_budget_exceeded():
    budget = Budget(max_papers=3, max_fetches=2)
    budget.check_papers(3)
    budget.check_fetches(2)
    with pytest.raises(PolicyViolation):
        budget.check_papers(4)
    with pytest.raises(PolicyViolation):
        budget.check_fetches(3)


def test_policy_budget_methods_delegate():
    policy = Policy(Budget(max_runtime_seconds=1.0, max_files_written=0))
    with pytest.raises(PolicyViolation):
        policy.check_runtime(5.0)
    with pytest.raises(PolicyViolation):
        policy.check_files(1)


def test_default_budget_is_conservative():
    budget = Budget()
    assert budget.max_papers <= 10
    assert budget.max_runtime_seconds <= 600
    assert budget.max_files_written <= 20
