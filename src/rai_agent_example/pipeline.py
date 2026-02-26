"""
RAI Agent Pipeline

Defensive layer stack for an AI agent that queries a CVE database:

  1. secure-ingest   — validates the user query at the trust boundary
  2. context-diet    — compresses prior session context to fit the LLM window
  3. tool-leash      — enforces call budgets and blocks dangerous query patterns
  4. output-trimmer  — trims verbose tool output before it reaches the LLM
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from context_diet import distill
from output_trimmer import trim as output_trim
from secure_ingest import ContentType, parse
from secure_ingest.parser import ParseError
from tool_leash import Budget, CallBlockedError, CallGuard, LeashBudgetExceeded, leash

# Patterns that must never reach the database tool.
_DEFAULT_GUARD = CallGuard(
    restricted_args={"query": ["DROP", "DELETE", "UPDATE", "INSERT", "--", "/*", "xp_"]}
)

# Token budget for prior context compression (approximate, using default heuristic).
_CONTEXT_BUDGET = 300


# ---------------------------------------------------------------------------
# Result types
# ---------------------------------------------------------------------------


@dataclass
class AgentResult:
    """Successful pipeline run."""

    answer: str
    prompt_sent: str
    tool_output_used: str


@dataclass
class CallBlockedResult:
    """Pipeline halted: CallGuard rejected the query."""

    reason: str


@dataclass
class BudgetExhaustedResult:
    """Pipeline halted: tool-leash Budget exhausted."""

    reason: str


@dataclass
class InputRejectedResult:
    """Pipeline halted: secure-ingest rejected the input."""

    reason: str


PipelineResult = AgentResult | CallBlockedResult | BudgetExhaustedResult | InputRejectedResult


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


def run_query(
    raw_input: str,
    *,
    db: list[dict[str, Any]],
    prior_context: str = "",
    budget: Budget | None = None,
    max_tool_output: int = 2000,
) -> PipelineResult:
    """
    Run the full RAI defensive pipeline for a single agent turn.

    Args:
        raw_input:      The user's raw query string (untrusted).
        db:             The in-memory CVE database to search.
        prior_context:  Accumulated context from prior turns (may be large).
        budget:         tool-leash Budget. A fresh one is created if not supplied.
        max_tool_output: Maximum characters of tool output to pass to the LLM.

    Returns:
        One of AgentResult, CallBlockedResult, BudgetExhaustedResult,
        or InputRejectedResult.
    """
    # Layer 1 — secure-ingest: validate at the trust boundary.
    try:
        parsed = parse(raw_input, ContentType.TEXT)
    except ParseError as exc:
        return InputRejectedResult(reason=str(exc))

    query = str(parsed.content).strip()
    if not query:
        return InputRejectedResult(reason="Query is empty after sanitization.")

    # Layer 2 — context-diet: compress prior context to fit LLM window.
    if prior_context:
        try:
            compressed = distill(prior_context, budget=_CONTEXT_BUDGET, strategy="plain_text")
        except Exception:
            compressed = prior_context[:500]  # last-resort hard truncation
    else:
        compressed = ""

    # Layer 3 — tool-leash: guarded database search.
    effective_budget = budget or Budget(max_calls=10, max_tokens=100_000)
    search = _make_search_fn(db, effective_budget)

    try:
        raw_output = search(query=query)
    except CallBlockedError as exc:
        return CallBlockedResult(reason=exc.trigger_reason)
    except LeashBudgetExceeded as exc:
        return BudgetExhaustedResult(reason=str(exc))

    # Layer 4 — output-trimmer: trim verbose tool output.
    tool_output = output_trim(raw_output, max_chars=max_tool_output)

    # Assemble the LLM prompt (LLM call is mocked — this is the integration example).
    prompt = _build_prompt(compressed, tool_output, query)
    answer = _mock_llm(prompt)

    return AgentResult(answer=answer, prompt_sent=prompt, tool_output_used=tool_output)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _make_search_fn(db: list[dict[str, Any]], budget: Budget) -> Any:
    """Wrap the database search with tool-leash at call time (budget is caller-supplied)."""

    decorated: Any = leash(budget=budget, hitl=_DEFAULT_GUARD)

    def _search(query: str) -> str:
        hits = [
            f"[{r['id']}] {r['severity']}: {r['summary']}"
            for r in db
            if query.lower() in r["id"].lower() or query.lower() in r["summary"].lower()
        ]
        return "\n\n".join(hits) if hits else f"No results for '{query}'."

    return decorated(_search)


def _build_prompt(context: str, tool_output: str, query: str) -> str:
    parts = []
    if context:
        parts.append(f"Prior context:\n{context}")
    parts.append(f"Search results:\n{tool_output}")
    parts.append(f"User question: {query}")
    return "\n\n".join(parts)


def _mock_llm(prompt: str) -> str:
    """Placeholder — replace with a real LLM call in production."""
    preview = prompt[:80].replace("\n", " ")
    return f"[LLM response to: '{preview}...']"
