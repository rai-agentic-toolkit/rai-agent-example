# rai-agent-example

**End-to-end integration example: all four RAI libraries protecting a single AI agent pipeline.**

This project exists for one purpose: to show how `context-diet`, `output-trimmer`, `secure-ingest`, and `tool-leash` compose into a coherent defensive layer for a real agent workflow. The libraries are developed independently; this project is where they meet.

## The Problem

A naive AI agent that calls tools has no guardrails:

- User input reaches tool calls unvalidated
- Prior context grows unbounded until the context window overflows
- Tools can be called infinitely, burning tokens and money
- Verbose tool output floods the context window, displacing useful content

## The Stack

```
raw user input
      │
      ▼
┌─────────────────────────────┐
│  1. secure-ingest           │  Validate at the trust boundary.
│     parse(input, TEXT)      │  Reject malformed or oversized input before
│                             │  it touches anything else.
└────────────┬────────────────┘
             │
             ▼
┌─────────────────────────────┐
│  2. context-diet            │  Compress accumulated prior context.
│     distill(context, budget)│  Keep the LLM window from overflowing
│                             │  as the session grows across turns.
└────────────┬────────────────┘
             │
             ▼
┌─────────────────────────────┐
│  3. tool-leash              │  Guard the tool call.
│     @leash(budget, hitl)    │  Block dangerous argument patterns.
│                             │  Enforce hard call and token limits.
└────────────┬────────────────┘
             │
             ▼
┌─────────────────────────────┐
│  4. output-trimmer          │  Trim tool output before the LLM sees it.
│     trim(output, max_chars) │  Prevent verbose results from crowding out
│                             │  the rest of the context.
└────────────┬────────────────┘
             │
             ▼
        LLM prompt
```

## Install

```bash
git clone https://github.com/rai-agentic-toolkit/rai-agent-example
cd rai-agent-example
python -m venv venv && source venv/bin/activate
pip install -e ".[dev]"
```

## Run the demo

```bash
python demo.py
```

## Run the tests

```bash
pytest tests/ -v
```

## What the tests cover

| Test | Layer verified |
|------|---------------|
| `test_valid_query_reaches_pipeline` | End-to-end happy path |
| `test_empty_query_is_rejected` | secure-ingest trust boundary |
| `test_compressed_context_fits_budget` | context-diet compression |
| `test_sql_injection_pattern_is_blocked` | tool-leash CallGuard |
| `test_budget_exhaustion_is_surfaced` | tool-leash Budget |
| `test_large_tool_output_is_trimmed` | output-trimmer |
| `test_small_tool_output_is_not_truncated` | output-trimmer pass-through |

## Architecture

The pipeline is a single function: `run_query(raw_input, ...)` in
`src/rai_agent_example/pipeline.py`. It returns a typed result object:

- `AgentResult` — success, includes the LLM answer and what was sent
- `CallBlockedResult` — tool-leash blocked the query
- `BudgetExhaustedResult` — tool-leash budget exhausted
- `InputRejectedResult` — secure-ingest rejected the input

The LLM call is mocked (`_mock_llm`). Replace it with your preferred client.

## Authors

Jesse Castro & Raven
