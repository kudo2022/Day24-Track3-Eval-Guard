from __future__ import annotations

"""A compact end-to-end RAG pipeline for local lab execution."""

from dataclasses import dataclass

from src.m1_chunking import chunk_hierarchical, load_documents
from src.m2_search import HybridSearch
from src.m3_rerank import CrossEncoderReranker
from src.m5_enrichment import enrich_chunks


@dataclass
class PipelineAnswer:
    answer: str
    contexts: list[str]


class SimpleRAGPipeline:
    def __init__(self, top_k: int = 3) -> None:
        self.top_k = top_k
        self.search = HybridSearch()
        self.reranker = CrossEncoderReranker()
        self._built = False

    def build(self) -> None:
        docs = load_documents()
        chunks: list[dict] = []
        for doc in docs:
            _, children = chunk_hierarchical(doc["text"], metadata=doc["metadata"])
            chunks.extend({"text": child.text, "metadata": child.metadata} for child in children)
        enriched = enrich_chunks(chunks, methods=["contextual", "metadata"])
        indexed_chunks = [{"text": item.enriched_text, "metadata": item.auto_metadata} for item in enriched]
        self.search.index(indexed_chunks)
        self._built = True

    def ask(self, question: str) -> PipelineAnswer:
        if not self._built:
            self.build()
        results = self.search.search(question, top_k=max(self.top_k * 2, self.top_k))
        reranked = self.reranker.rerank(
            question,
            [{"text": result.text, "score": result.score, "metadata": result.metadata} for result in results],
            top_k=self.top_k,
        )
        contexts = [item.text for item in reranked] or [item.text for item in results[: self.top_k]]
        answer = contexts[0] if contexts else "Khong tim thay thong tin."
        return PipelineAnswer(answer=answer, contexts=contexts)
