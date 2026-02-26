"""
RAI library benchmarks.

Measures compression ratio, trim ratio, parse latency, and decorator overhead
for all four RAI libraries used in the agent pipeline.

Run:
    python benchmarks/bench.py
"""

from __future__ import annotations

import json
import statistics
import time
import warnings
from dataclasses import dataclass

warnings.filterwarnings("ignore", category=RuntimeWarning)

# Simple char-based token heuristic (4 chars ≈ 1 token) — avoids tiktoken dependency.
_token_counter = lambda s: max(1, len(s) // 4)  # noqa: E731


# ---------------------------------------------------------------------------
# Result type
# ---------------------------------------------------------------------------


@dataclass
class BenchResult:
    """One benchmark measurement."""

    label: str
    input_chars: int
    output_chars: int
    latency_us: float  # microseconds per call (median over reps)

    @property
    def ratio(self) -> float:
        """output / input — lower means more compression. 1.0 for latency-only rows."""
        return self.output_chars / self.input_chars if self.input_chars else 1.0


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _median_us(fn: object, reps: int) -> float:
    """Return median single-call latency in microseconds."""
    import collections.abc

    assert isinstance(fn, collections.abc.Callable)
    samples: list[float] = []
    for _ in range(reps):
        t0 = time.perf_counter()
        fn()  # type: ignore[operator]
        samples.append(time.perf_counter() - t0)
    return statistics.median(samples) * 1_000_000


# ---------------------------------------------------------------------------
# context-diet
# ---------------------------------------------------------------------------

_PYTHON_SNIPPET = """\
def process(items):
    results = []
    for item in items:
        if item.is_valid():
            results.append(item.transform())
    return results

class DataPipeline:
    def __init__(self, config):
        self.config = config
        self.steps = []

    def add_step(self, step):
        self.steps.append(step)
        return self

    def run(self, data):
        for step in self.steps:
            data = step(data)
        return data
"""


def bench_context_diet(reps: int = 30) -> list[BenchResult]:
    from context_diet import distill

    tc = _token_counter
    cases: list[tuple[str, str, int]] = [
        ("small text  (  500 chars, budget= 50)", "word " * 100, 50),
        ("medium text ( 5000 chars, budget=200)", "word " * 1000, 200),
        ("large text  (50000 chars, budget=500)", "word " * 10000, 500),
        ("python code ( 2000 chars, budget=100)", _PYTHON_SNIPPET * 10, 100),
    ]

    results: list[BenchResult] = []
    for label, content, budget in cases:
        out = distill(content, budget=budget, strategy="text", token_counter=tc)
        lat = _median_us(
            lambda c=content, b=budget: distill(c, budget=b, strategy="text", token_counter=tc),
            reps,
        )
        results.append(BenchResult(f"context-diet  | {label}", len(content), len(out), lat))
    return results


# ---------------------------------------------------------------------------
# output-trimmer
# ---------------------------------------------------------------------------

_TRACEBACK = (
    "Traceback (most recent call last):\n"
    + "  File 'pipeline.py', line 42, in run_query\n"
    + "    result = search(query=query)\n" * 15
    + "  File 'search.py', line 8, in search\n"
    + "    raise RuntimeError('connection refused: ' + 'x' * 120)\n" * 5
    + "RuntimeError: connection refused: "
    + "x" * 120
)

_BIG_JSON = json.dumps(
    [
        {"id": i, "severity": "HIGH", "data": "x" * 300, "meta": {"score": i * 0.1}}
        for i in range(80)
    ]
)

_MARKDOWN = (
    "# CVE Report\n\n"
    + (
        "| CVE ID | Severity | CVSS | Summary |\n"
        "|--------|----------|------|---------|\n"
        "| CVE-2024-001 | HIGH | 8.1 | Buffer overflow in libfoo |\n"
    )
    * 60
)

_PLAIN = "The quick brown fox jumps over the lazy dog. " * 200


def bench_output_trimmer(reps: int = 100) -> list[BenchResult]:
    from output_trimmer import trim

    cases: list[tuple[str, str, int]] = [
        ("traceback   (trim to  500)", _TRACEBACK, 500),
        ("json        (trim to 1000)", _BIG_JSON, 1000),
        ("markdown    (trim to  800)", _MARKDOWN, 800),
        ("plain text  (trim to  300)", _PLAIN, 300),
    ]

    results: list[BenchResult] = []
    for label, content, limit in cases:
        out = trim(content, max_chars=limit)
        lat = _median_us(lambda c=content, lim=limit: trim(c, max_chars=lim), reps)
        results.append(BenchResult(f"output-trimmer| {label}", len(content), len(out), lat))
    return results


# ---------------------------------------------------------------------------
# secure-ingest
# ---------------------------------------------------------------------------


def bench_secure_ingest(reps: int = 100) -> list[BenchResult]:
    from secure_ingest import ContentType, parse

    cases: list[tuple[str, str, ContentType]] = [
        ("small  (   50 chars)", "hello world and more text here for test", ContentType.TEXT),
        ("medium (  500 chars)", "safe input text " * 30, ContentType.TEXT),
        ("large  ( 5000 chars)", "safe input text " * 300, ContentType.TEXT),
    ]

    results: list[BenchResult] = []
    for label, content, ct in cases:
        result = parse(content, ct)
        out_chars = len(str(result.content))
        lat = _median_us(lambda c=content, t=ct: parse(c, t), reps)
        results.append(BenchResult(f"secure-ingest | {label}", len(content), out_chars, lat))
    return results


# ---------------------------------------------------------------------------
# tool-leash
# ---------------------------------------------------------------------------


def bench_tool_leash(reps: int = 500) -> list[BenchResult]:
    from tool_leash import Budget, leash

    def bare_fn(x: int) -> int:
        return x * 2

    budget: Budget = Budget(max_calls=reps * 10)
    decorated_fn = leash(budget=budget)(bare_fn)

    bare_lat = _median_us(lambda: bare_fn(x=42), reps)
    leashed_lat = _median_us(lambda: decorated_fn(x=42), reps)
    overhead = max(0.0, leashed_lat - bare_lat)

    return [
        BenchResult("tool-leash    | bare call", 0, 0, bare_lat),
        BenchResult("tool-leash    | leashed call", 0, 0, leashed_lat),
        BenchResult("tool-leash    | overhead (leashed − bare)", 0, 0, overhead),
    ]


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------


def _print_table(results: list[BenchResult]) -> None:
    header = (
        f"{'Label':<50}  {'In (chars)':>10}  {'Out (chars)':>11}  {'Ratio':>7}  {'Latency':>10}"
    )
    print(f"\n{header}")
    print("─" * len(header))
    prev_lib = ""
    for r in results:
        lib = r.label.split("|")[0].strip()
        if lib != prev_lib and prev_lib:
            print()
        prev_lib = lib
        ratio_str = f"{r.ratio:.1%}" if r.input_chars else "   n/a"
        in_str = f"{r.input_chars:,}" if r.input_chars else "   —"
        out_str = f"{r.output_chars:,}" if r.output_chars else "   —"
        print(
            f"{r.label:<50}  {in_str:>10}  {out_str:>11}  {ratio_str:>7}  {r.latency_us:>9.1f}µs"
        )


if __name__ == "__main__":
    import sys

    print("RAI Library Benchmarks")
    print("=" * 90)

    bench_fns = [
        ("context-diet", bench_context_diet),
        ("output-trimmer", bench_output_trimmer),
        ("secure-ingest", bench_secure_ingest),
        ("tool-leash", bench_tool_leash),
    ]

    all_results: list[BenchResult] = []
    for name, fn in bench_fns:
        print(f"  running {name}...", end="", flush=True)
        try:
            results = fn()
            all_results.extend(results)
            print(f" {len(results)} measurements")
        except Exception as exc:  # noqa: BLE001
            print(f" FAILED: {exc}", file=sys.stderr)

    _print_table(all_results)
    print()
