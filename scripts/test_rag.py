"""
RAG Pipeline Integration Test — Phase 3.

Proves the full Hybrid RAG pipeline works end-to-end across all 20 runbooks:
  1. Indexes all runbooks (Dense + BM25)
  2. Runs incident queries matching our seeded failure scenarios
  3. Asserts the correct runbook surfaces as #1 for each query

Run:
    poetry run python scripts/test_rag.py
"""

import os
import sys

# Ensure project root is on the path when running as a standalone script
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rag.pipeline import HybridRAGPipeline


def run_test(pipeline: HybridRAGPipeline, query: str, expected_source: str) -> bool:
    """Runs a single search and checks that expected_source is the top result."""
    results = pipeline.search_runbooks(query)

    print(f'\nQuery: "{query}"')
    print("-" * 60)

    passed = False
    for i, res in enumerate(results):
        marker = " <-- TOP" if i == 0 else ""
        print(
            f"  Result {i + 1} | Score: {res['rerank_score']:+.3f} | Source: {res['source']}{marker}"
        )
        print(f"           {res['text'][:120].strip()}...")

    if results and expected_source in results[0]["source"]:
        print(f"  [PASS] Correct runbook ranked #1: {results[0]['source']}")
        passed = True
    else:
        top = results[0]["source"] if results else "no results"
        print(f"  [FAIL] Expected {expected_source}, got {top}")

    return passed


if __name__ == "__main__":
    print("=" * 60)
    print("  Hybrid RAG Pipeline — Integration Test")
    print("=" * 60)

    pipeline = HybridRAGPipeline()
    pipeline.build_all_indexes()

    test_cases = [
        ("503 errors and connection pool exhaustion", "RB-001"),
        ("payment gateway 429 too many requests rate limit", "RB-002"),
        ("Redis connection pool exhaustion ERR_REDIS_POOL_503", "RB-004"),
        ("Postgres slow queries N+1 regression order-service", "RB-005"),
        ("memory leak Python GC pressure OOM_KILLER", "RB-006"),
        ("ERR_TLS_CERT_EXPIRED certificate verify failed", "RB-008"),
        ("ERR_CIRCUIT_OPEN fast fail 503 under 10ms", "RB-015"),
    ]

    results = [run_test(pipeline, query=q, expected_source=src) for q, src in test_cases]

    print("\n" + "=" * 60)
    passed = sum(results)
    print(f"  {passed}/{len(results)} tests passed")
    print("=" * 60)

    sys.exit(0 if all(results) else 1)
