from __future__ import annotations

"""Module 1: lightweight chunking helpers used by the lab."""

from dataclasses import dataclass, field
import os
import re
from typing import Iterable

from config import DATA_DIR, HIERARCHICAL_CHILD_SIZE, HIERARCHICAL_PARENT_SIZE


@dataclass
class Chunk:
    text: str
    metadata: dict = field(default_factory=dict)
    parent_id: str | None = None


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _split_sentences(text: str) -> list[str]:
    text = text.replace("\r\n", "\n")
    sentences = re.split(r"(?<=[.!?])\s+|\n{2,}", text)
    return [_clean_text(sentence) for sentence in sentences if _clean_text(sentence)]


def _chunk_by_size(parts: Iterable[str], chunk_size: int, overlap: int) -> list[str]:
    chunks: list[str] = []
    current = ""
    for part in parts:
        candidate = f"{current} {part}".strip() if current else part
        if current and len(candidate) > chunk_size:
            chunks.append(current.strip())
            if overlap > 0 and len(current) > overlap:
                current = f"{current[-overlap:].strip()} {part}".strip()
            else:
                current = part
        else:
            current = candidate
    if current.strip():
        chunks.append(current.strip())
    return chunks


def load_documents(data_dir: str = DATA_DIR) -> list[dict]:
    """Load markdown files from the data directory, with optional PDF fallback."""
    documents: list[dict] = []
    for entry in sorted(os.listdir(data_dir)):
        path = os.path.join(data_dir, entry)
        if os.path.isdir(path):
            continue

        text = ""
        if entry.lower().endswith(".md"):
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
        elif entry.lower().endswith(".pdf"):
            try:
                from pypdf import PdfReader

                reader = PdfReader(path)
                extracted = [page.extract_text() or "" for page in reader.pages[:5]]
                text = "\n".join(piece for piece in extracted if piece.strip())
            except Exception:
                text = ""

        text = text.strip()
        if not text:
            continue

        title = os.path.splitext(entry)[0]
        documents.append(
            {
                "text": text,
                "metadata": {"source": entry, "title": title},
            }
        )
    return documents


def chunk_basic(
    text: str,
    chunk_size: int = 500,
    overlap: int = 50,
    metadata: dict | None = None,
) -> list[Chunk]:
    """Basic paragraph-aware chunking."""
    metadata = dict(metadata or {})
    paragraphs = [paragraph.strip() for paragraph in text.split("\n\n") if paragraph.strip()]
    if not paragraphs:
        cleaned = _clean_text(text)
        return [Chunk(text=cleaned, metadata=metadata)] if cleaned else []

    sized_chunks = _chunk_by_size(paragraphs, chunk_size=chunk_size, overlap=overlap)
    return [Chunk(text=chunk, metadata=dict(metadata)) for chunk in sized_chunks if chunk]


def chunk_semantic(
    text: str,
    threshold: float = 0.5,
    metadata: dict | None = None,
) -> list[Chunk]:
    """A simple semantic-ish chunker using sentence overlap."""
    metadata = dict(metadata or {})
    sentences = _split_sentences(text)
    if not sentences:
        return []

    groups: list[list[str]] = []
    current_group: list[str] = [sentences[0]]
    current_terms = set(re.findall(r"\w+", sentences[0].lower()))

    for sentence in sentences[1:]:
        terms = set(re.findall(r"\w+", sentence.lower()))
        denominator = max(len(current_terms | terms), 1)
        similarity = len(current_terms & terms) / denominator
        if similarity >= max(0.05, threshold / 5) or len(" ".join(current_group)) < 120:
            current_group.append(sentence)
            current_terms |= terms
        else:
            groups.append(current_group)
            current_group = [sentence]
            current_terms = set(terms)

    groups.append(current_group)
    return [Chunk(text=" ".join(group).strip(), metadata=dict(metadata)) for group in groups]


def chunk_hierarchical(
    text: str,
    parent_size: int = HIERARCHICAL_PARENT_SIZE,
    child_size: int = HIERARCHICAL_CHILD_SIZE,
    metadata: dict | None = None,
) -> tuple[list[Chunk], list[Chunk]]:
    """Return larger parent chunks and smaller children linked by parent_id."""
    metadata = dict(metadata or {})
    parents = chunk_basic(text, chunk_size=parent_size, overlap=100, metadata=metadata)
    for index, parent in enumerate(parents, start=1):
        parent_id = f"{metadata.get('title', 'doc')}-p{index}"
        parent.parent_id = parent_id
        parent.metadata = {**parent.metadata, "parent_id": parent_id}

    children: list[Chunk] = []
    for parent in parents:
        child_parts = _split_sentences(parent.text) or [parent.text]
        child_texts = _chunk_by_size(
            child_parts,
            chunk_size=child_size,
            overlap=min(20, max(0, child_size // 8)),
        )
        child_chunks = [
            Chunk(
                text=child_text,
                metadata={**parent.metadata, "section_parent": parent.parent_id},
            )
            for child_text in child_texts
        ]
        for child in child_chunks:
            child.parent_id = parent.parent_id
            children.append(child)
    return parents, children


def chunk_structure_aware(text: str, metadata: dict | None = None) -> list[Chunk]:
    """Chunk markdown-like content by section headers when available."""
    metadata = dict(metadata or {})
    lines = text.splitlines()
    chunks: list[Chunk] = []
    current_header = metadata.get("title", "document")
    current_lines: list[str] = []

    def flush() -> None:
        if not current_lines:
            return
        section_text = "\n".join(current_lines).strip()
        if section_text:
            chunks.append(
                Chunk(
                    text=section_text,
                    metadata={**metadata, "section": current_header},
                )
            )

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("#"):
            flush()
            current_lines = [stripped]
            current_header = stripped.lstrip("#").strip() or current_header
        else:
            current_lines.append(line)
    flush()

    if not chunks:
        return chunk_basic(text, metadata=metadata)
    return chunks


def compare_strategies(documents: list[dict]) -> dict[str, dict]:
    """Compare chunk counts across strategies for a document list."""
    stats = {
        "basic": {"chunks": 0},
        "semantic": {"chunks": 0},
        "hierarchical": {"parents": 0, "children": 0},
        "structure": {"chunks": 0},
    }
    for document in documents:
        basic = chunk_basic(document["text"], metadata=document.get("metadata"))
        semantic = chunk_semantic(document["text"], metadata=document.get("metadata"))
        parents, children = chunk_hierarchical(document["text"], metadata=document.get("metadata"))
        structure = chunk_structure_aware(document["text"], metadata=document.get("metadata"))

        stats["basic"]["chunks"] += len(basic)
        stats["semantic"]["chunks"] += len(semantic)
        stats["hierarchical"]["parents"] += len(parents)
        stats["hierarchical"]["children"] += len(children)
        stats["structure"]["chunks"] += len(structure)
    return stats
