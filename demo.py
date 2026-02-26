"""
RAI Agent Pipeline — runnable demo.

Shows all four defensive layers in action. No API key required.

Run:
    python demo.py
"""

from tool_leash import Budget

from rai_agent_example.pipeline import (
    AgentResult,
    BudgetExhaustedResult,
    CallBlockedResult,
    InputRejectedResult,
    run_query,
)

MOCK_DB = [
    {
        "id": "CVE-2024-001",
        "severity": "HIGH",
        "summary": (
            "Buffer overflow in libfoo <= 1.2.3 allows remote attackers to execute "
            "arbitrary code via a crafted packet. Patch available in 1.2.4. "
            "CVSS score: 8.1. Affects all platforms. " * 5
        ),
    },
    {
        "id": "CVE-2024-002",
        "severity": "CRITICAL",
        "summary": (
            "Unsafe deserialization in bar-framework 3.0.0-3.1.1 enables RCE without "
            "authentication. Patch: upgrade to 3.1.2. CVSS score: 9.8. " * 5
        ),
    },
    {
        "id": "CVE-2023-999",
        "severity": "MEDIUM",
        "summary": "Reflected XSS in baz-dashboard admin panel. Affects < 2.0. " * 3,
    },
]

PRIOR_CONTEXT = (
    "Session summary: user is researching recent CVEs for a penetration test scoping exercise. "
    "Previous turns confirmed CVE-2024-002 is in scope. "
    "Additional notes: " + ("..." * 300)  # simulate accumulated verbose session history
)


def display(label: str, result: object) -> None:
    print(f"\n{'─' * 60}")
    print(f"  {label}")
    print(f"{'─' * 60}")
    if isinstance(result, AgentResult):
        print("  STATUS : SUCCESS")
        print(f"  ANSWER : {result.answer}")
        print(f"  PROMPT : {result.prompt_sent[:120].replace(chr(10), ' ')}...")
        print(f"  TOOL   : {len(result.tool_output_used)} chars used")
    elif isinstance(result, CallBlockedResult):
        print("  STATUS : BLOCKED (CallGuard)")
        print(f"  REASON : {result.reason}")
    elif isinstance(result, BudgetExhaustedResult):
        print("  STATUS : BLOCKED (Budget exhausted)")
        print(f"  REASON : {result.reason}")
    elif isinstance(result, InputRejectedResult):
        print("  STATUS : REJECTED (secure-ingest)")
        print(f"  REASON : {result.reason}")


if __name__ == "__main__":
    print("\nRAI Agent Pipeline Demo")
    print("=" * 60)

    # 1. Normal query with verbose prior context — all four layers fire
    display(
        "Normal query + verbose prior context (all four layers)",
        run_query("CVE-2024", db=MOCK_DB, prior_context=PRIOR_CONTEXT, max_tool_output=300),
    )

    # 2. SQL injection — CallGuard blocks it
    display(
        "SQL injection attempt — tool-leash CallGuard",
        run_query("CVE'; DROP TABLE cves; --", db=MOCK_DB),
    )

    # 3. Empty input — secure-ingest rejects it
    display(
        "Empty input — secure-ingest trust boundary",
        run_query("", db=MOCK_DB),
    )

    # 4. Budget exhaustion — two calls, budget of 1
    tight = Budget(max_calls=1)
    display(
        "First call (budget=1) — succeeds", run_query("CVE-2024-001", db=MOCK_DB, budget=tight)
    )
    display(
        "Second call (budget=1) — exhausted", run_query("CVE-2024-002", db=MOCK_DB, budget=tight)
    )
