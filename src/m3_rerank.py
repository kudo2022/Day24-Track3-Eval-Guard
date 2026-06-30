from __future__ import annotations

"""Module 3: deterministic reranking helpers."""

from dataclasses import dataclass
import re
import time


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.lower()))


@dataclass
class RerankResult:
    text: str
    score: float
    rerank_score: float
    metadata: dict


class CrossEncoderReranker:
    def __init__(self, model_name: str = "heuristic-cross-encoder") -> None:
        self.model_name = model_name

    def rerank(self, query: str, docs: list[dict], top_k: int = 3) -> list[RerankResult]:
        query_terms = _tokens(query)
        reranked: list[RerankResult] = []
        for doc in docs:
            base_score = float(doc.get("score", 0.0))
            doc_terms = _tokens(doc.get("text", ""))
            overlap = len(query_terms & doc_terms)
            coverage = overlap / max(len(query_terms), 1)
            rerank_score = (base_score * 0.4) + (coverage * 0.6)
            reranked.append(
                RerankResult(
                    text=doc.get("text", ""),
                    score=base_score,
                    rerank_score=round(rerank_score, 6),
                    metadata=dict(doc.get("metadata", {})),
                )
            )
        reranked.sort(key=lambda item: item.rerank_score, reverse=True)
        return reranked[:top_k]


def benchmark_reranker(
    reranker: CrossEncoderReranker,
    query: str,
    docs: list[dict],
    n_runs: int = 5,
) -> dict:
    timings: list[float] = []
    for _ in range(max(1, n_runs)):
        start = time.perf_counter()
        reranker.rerank(query, docs)
        timings.append((time.perf_counter() - start) * 1000)
    return {
        "avg_ms": round(sum(timings) / len(timings), 3),
        "min_ms": round(min(timings), 3),
        "max_ms": round(max(timings), 3),
    }
