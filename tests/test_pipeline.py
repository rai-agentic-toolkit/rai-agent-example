"""
Tests for the RAI agent pipeline.

Each test is Red before the pipeline module exists, then Green after.
"""

from rai_agent_example.pipeline import (
    AgentResult,
    BudgetExhaustedResult,
    CallBlockedResult,
    run_query,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

MOCK_DB = [
    {"id": "CVE-2024-001", "severity": "HIGH", "summary": "Buffer overflow in libfoo <= 1.2."},
    {"id": "CVE-2024-002", "severity": "CRITICAL", "summary": "RCE via unsafe deserialization."},
    {"id": "CVE-2023-999", "severity": "MEDIUM", "summary": "XSS in dashboard component."},
]


# ---------------------------------------------------------------------------
# Layer 1 — secure-ingest: trust boundary
# ---------------------------------------------------------------------------


def test_valid_query_reaches_pipeline():
    """A clean text query is accepted and produces an AgentResult."""
    result = run_query("CVE-2024", db=MOCK_DB)
    assert isinstance(result, AgentResult)
    assert result.answer  # non-empty answer


def test_empty_query_is_rejected():
    """An empty string is rejected at the trust boundary."""
    result = run_query("", db=MOCK_DB)
    # secure-ingest strict mode raises ParseError on empty-ish input
    # The pipeline should surface this as a non-AgentResult
    assert not isinstance(result, AgentResult)


# ---------------------------------------------------------------------------
# Layer 2 — context-diet: prior context compression
# ---------------------------------------------------------------------------


def test_compressed_context_fits_budget():
    """Prior context is compressed to fit the token budget before the LLM call."""
    long_prior = "Prior session notes: " + ("detail " * 2000)
    result = run_query("CVE-2024", db=MOCK_DB, prior_context=long_prior)
    assert isinstance(result, AgentResult)
    # The prompt sent to the LLM must be shorter than the raw prior context
    assert len(result.prompt_sent) < len(long_prior) + 200


# ---------------------------------------------------------------------------
# Layer 3 — tool-leash: call budget and call guard
# ---------------------------------------------------------------------------


def test_sql_injection_pattern_is_blocked():
    """A query containing a SQL injection pattern is blocked by CallGuard."""
    result = run_query("CVE'; DROP TABLE cves; --", db=MOCK_DB)
    assert isinstance(result, CallBlockedResult)
    assert result.reason  # reason string is non-empty


def test_budget_exhaustion_is_surfaced():
    """After max_calls is exhausted, further calls return BudgetExhaustedResult."""
    from tool_leash import Budget

    tight_budget = Budget(max_calls=1)
    run_query("CVE-2024-001", db=MOCK_DB, budget=tight_budget)  # uses the 1 call
    result = run_query("CVE-2024-002", db=MOCK_DB, budget=tight_budget)
    assert isinstance(result, BudgetExhaustedResult)


# ---------------------------------------------------------------------------
# Layer 4 — output-trimmer: tool output fits in context window
# ---------------------------------------------------------------------------


def test_large_tool_output_is_trimmed():
    """When the DB returns very large results, output-trimmer ensures they fit."""
    huge_db = [
        {"id": f"CVE-2024-{i:04d}", "severity": "HIGH", "summary": "x" * 500} for i in range(100)
    ]
    result = run_query("CVE", db=huge_db, max_tool_output=300)
    assert isinstance(result, AgentResult)
    assert len(result.tool_output_used) <= 300


def test_small_tool_output_is_not_truncated():
    """Small results are passed through without modification."""
    small_db = [{"id": "CVE-2024-001", "severity": "HIGH", "summary": "Short."}]
    result = run_query("CVE-2024-001", db=small_db, max_tool_output=10_000)
    assert isinstance(result, AgentResult)
    assert "CVE-2024-001" in result.tool_output_used
