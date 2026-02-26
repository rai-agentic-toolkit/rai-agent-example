"""
Smoke tests for the benchmark suite.

Each benchmark function must return valid BenchResult objects with sensible values.
These run with tiny rep counts so the test suite stays fast.
"""

from benchmarks.bench import (
    BenchResult,
    bench_context_diet,
    bench_output_trimmer,
    bench_secure_ingest,
    bench_tool_leash,
)


def test_context_diet_bench_returns_compressed_results():
    results = bench_context_diet(reps=2)
    assert len(results) >= 2
    for r in results:
        assert isinstance(r, BenchResult)
        assert r.input_chars > 0
        assert r.output_chars > 0
        assert r.output_chars < r.input_chars, (
            f"{r.label}: expected compression, got {r.ratio:.1%}"
        )
        assert r.latency_us > 0


def test_output_trimmer_bench_returns_trimmed_results():
    results = bench_output_trimmer(reps=2)
    assert len(results) >= 2
    for r in results:
        assert isinstance(r, BenchResult)
        assert r.output_chars <= r.input_chars
        assert r.latency_us > 0


def test_secure_ingest_bench_returns_results():
    results = bench_secure_ingest(reps=2)
    assert len(results) >= 2
    for r in results:
        assert isinstance(r, BenchResult)
        assert r.latency_us > 0


def test_tool_leash_bench_returns_three_rows():
    results = bench_tool_leash(reps=20)
    assert len(results) == 3
    labels = {r.label for r in results}
    assert any("bare" in lbl for lbl in labels)
    assert any("leashed" in lbl for lbl in labels)
    assert any("overhead" in lbl for lbl in labels)
    for r in results:
        assert isinstance(r, BenchResult)
        assert r.latency_us >= 0


def test_bench_result_ratio():
    r = BenchResult(label="test", input_chars=1000, output_chars=250, latency_us=50.0)
    assert r.ratio == 0.25

    r_zero = BenchResult(label="test", input_chars=0, output_chars=0, latency_us=1.0)
    assert r_zero.ratio == 1.0  # safe default for latency-only rows
