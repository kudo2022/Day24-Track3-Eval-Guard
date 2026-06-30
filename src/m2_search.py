from __future__ import annotations

"""Module 2: lightweight lexical and dense-ish search."""

from collections import Counter, defaultdict
from dataclasses import dataclass
import math
import re
from typing import Iterable


def _tokens(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def segment_vietnamese(text: str) -> str:
    """Return a normalized token string."""
    return " ".join(_tokens(text))


@dataclass
class SearchResult:
    text: str
    score: float
    metadata: dict
    method: str


class BM25Search:
    def __init__(self) -> None:
        self._collections: dict[str, list[dict]] = defaultdict(list)
        self._avgdl: dict[str, float] = {}
        self._doc_freqs: dict[str, Counter] = {}

    def index(self, chunks: list[dict], collection: str = "default") -> None:
        self._collections[collection] = list(chunks)
        tokenized = [_tokens(chunk["text"]) for chunk in chunks]
        self._avgdl[collection] = (
            sum(len(tokens) for tokens in tokenized) / max(len(tokenized), 1)
        )
        frequencies: Counter = Counter()
        for tokens in tokenized:
            frequencies.update(set(tokens))
        self._doc_freqs[collection] = frequencies

    def search(self, query: str, top_k: int = 5, collection: str = "default") -> list[SearchResult]:
        chunks = self._collections.get(collection, [])
        if not chunks:
            return []

        query_terms = _tokens(query)
        avgdl = self._avgdl.get(collection, 1.0)
        doc_freqs = self._doc_freqs.get(collection, Counter())
        total_docs = max(len(chunks), 1)

        results: list[SearchResult] = []
        for chunk in chunks:
            terms = _tokens(chunk["text"])
            counts = Counter(terms)
            score = 0.0
            for term in query_terms:
                if term not in counts:
                    continue
                df = doc_freqs.get(term, 0)
                idf = math.log(1 + (total_docs - df + 0.5) / (df + 0.5))
                tf = counts[term]
                numerator = tf * 2.2
                denominator = tf + 1.2 * (1 - 0.75 + 0.75 * len(terms) / max(avgdl, 1e-6))
                score += idf * (numerator / max(denominator, 1e-6))
            if score > 0:
                results.append(
                    SearchResult(
                        text=chunk["text"],
                        score=round(score, 6),
                        metadata=dict(chunk.get("metadata", {})),
                        method="bm25",
                    )
                )
        results.sort(key=lambda item: item.score, reverse=True)
        return results[:top_k]


class DenseSearch:
    def __init__(self) -> None:
        self._collections: dict[str, list[dict]] = defaultdict(list)

    def index(self, chunks: list[dict], collection: str = "default") -> None:
        self._collections[collection] = list(chunks)

    def search(self, query: str, top_k: int = 5, collection: str = "default") -> list[SearchResult]:
        chunks = self._collections.get(collection, [])
        if not chunks:
            return []

        query_terms = set(_tokens(query))
        results: list[SearchResult] = []
        for chunk in chunks:
            chunk_terms = set(_tokens(chunk["text"]))
            union = len(query_terms | chunk_terms) or 1
            score = len(query_terms & chunk_terms) / union
            if score > 0:
                results.append(
                    SearchResult(
                        text=chunk["text"],
                        score=round(score, 6),
                        metadata=dict(chunk.get("metadata", {})),
                        method="dense",
                    )
                )
        results.sort(key=lambda item: item.score, reverse=True)
        return results[:top_k]


def reciprocal_rank_fusion(
    result_lists: Iterable[list[SearchResult]],
    top_k: int = 5,
    k: int = 60,
) -> list[SearchResult]:
    fused_scores: dict[str, float] = {}
    first_seen: dict[str, SearchResult] = {}
    for results in result_lists:
        for rank, result in enumerate(results, start=1):
            fused_scores[result.text] = fused_scores.get(result.text, 0.0) + 1.0 / (k + rank)
            first_seen.setdefault(result.text, result)

    merged: list[SearchResult] = []
    for text, score in sorted(fused_scores.items(), key=lambda item: item[1], reverse=True):
        base = first_seen[text]
        merged.append(
            SearchResult(
                text=base.text,
                score=round(score, 6),
                metadata=dict(base.metadata),
                method="hybrid",
            )
        )
    return merged[:top_k]


class HybridSearch:
    def __init__(self) -> None:
        self.bm25 = BM25Search()
        self.dense = DenseSearch()

    def index(self, chunks: list[dict], collection: str = "default") -> None:
        self.bm25.index(chunks, collection=collection)
        self.dense.index(chunks, collection=collection)

    def search(self, query: str, top_k: int = 5, collection: str = "default") -> list[SearchResult]:
        bm25_results = self.bm25.search(query, top_k=max(top_k * 2, top_k), collection=collection)
        dense_results = self.dense.search(query, top_k=max(top_k * 2, top_k), collection=collection)
        return reciprocal_rank_fusion([bm25_results, dense_results], top_k=top_k)
