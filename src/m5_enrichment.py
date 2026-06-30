from __future__ import annotations

"""Module 5: simple chunk enrichment helpers."""

from dataclasses import dataclass, field
import re


@dataclass
class EnrichedChunk:
    original_text: str
    enriched_text: str
    auto_metadata: dict = field(default_factory=dict)
    summary: str = ""
    hypothesis_questions: list[str] = field(default_factory=list)


def summarize_chunk(text: str, max_length: int = 180) -> str:
    clean = " ".join(text.split())
    if len(clean) <= max_length:
        return clean
    return clean[: max_length - 3].rstrip() + "..."


def generate_hypothesis_questions(text: str, n_questions: int = 3) -> list[str]:
    lower = text.lower()
    prompts: list[str] = []
    if "nghi phep" in lower or "nghỉ phép" in lower:
        prompts.append("Nhan vien duoc nghi phep bao nhieu ngay?")
    if "bao hiem" in lower or "bảo hiểm" in lower:
        prompts.append("Quyen loi bao hiem duoc ap dung nhu the nao?")
    if any(char.isdigit() for char in text):
        prompts.append("Con so quan trong trong chinh sach nay la gi?")
    if "mat khau" in lower or "mật khẩu" in lower:
        prompts.append("Yeu cau doi voi mat khau la gi?")
    if not prompts:
        prompts.append("Noi dung chinh cua doan nay la gi?")
    return prompts[: max(1, n_questions)]


def contextual_prepend(text: str, context_title: str) -> str:
    return f"[Context: {context_title}]\n{text}"


def extract_metadata(text: str) -> dict:
    years = sorted(set(re.findall(r"\b20\d{2}\b", text)))
    amounts = re.findall(r"\b\d[\d\.,]*\s*(?:VND|VNĐ|USD|triệu|trieu)?\b", text, flags=re.IGNORECASE)
    topics = []
    lower = text.lower()
    for keyword in ("nghỉ phép", "bao hiem", "bao hiểm", "lương", "luong", "vpn", "mật khẩu", "mat khau"):
        if keyword in lower:
            topics.append(keyword)
    return {
        "years": years,
        "amounts": amounts[:5],
        "topics": topics,
    }


def enrich_chunks(chunks: list[dict], methods: list[str] | None = None) -> list[EnrichedChunk]:
    methods = list(methods or ["summary", "questions", "metadata", "contextual"])
    enriched: list[EnrichedChunk] = []
    for chunk in chunks:
        text = chunk.get("text", "")
        metadata = dict(chunk.get("metadata", {}))
        title = metadata.get("title") or metadata.get("source") or "document"
        summary = summarize_chunk(text) if "summary" in methods else ""
        questions = generate_hypothesis_questions(text) if "questions" in methods else []
        auto_metadata = {**metadata}
        if "metadata" in methods:
            auto_metadata.update(extract_metadata(text))

        enriched_text = text
        if "contextual" in methods:
            enriched_text = contextual_prepend(enriched_text, title)
        if summary:
            enriched_text = f"{enriched_text}\n\nSummary: {summary}"
        if questions:
            enriched_text = f"{enriched_text}\n\nPossible questions: {' | '.join(questions)}"

        enriched.append(
            EnrichedChunk(
                original_text=text,
                enriched_text=enriched_text,
                auto_metadata=auto_metadata,
                summary=summary,
                hypothesis_questions=questions,
            )
        )
    return enriched
