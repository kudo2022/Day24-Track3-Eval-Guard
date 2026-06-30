from __future__ import annotations

"""Module 4: lightweight RAG evaluation helpers."""

from dataclasses import asdict, dataclass
import json
import os
import re

from config import TEST_SET_PATH


DIAGNOSTIC_TREE = {
    "faithfulness": ("LLM hallucinating", "Tighten the answer prompt and ground answers in retrieved text."),
    "answer_relevancy": ("Answer misses the question", "Improve prompting and query understanding."),
    "context_precision": ("Too much irrelevant context", "Improve retrieval ranking and filters."),
    "context_recall": ("Relevant evidence missing", "Improve chunking and broaden search recall."),
}


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.lower()))


def _overlap_ratio(a: str, b: str) -> float:
    a_tokens = _tokens(a)
    b_tokens = _tokens(b)
    if not a_tokens or not b_tokens:
        return 0.0
    return len(a_tokens & b_tokens) / len(a_tokens | b_tokens)


@dataclass
class EvalResult:
    question: str
    answer: str
    contexts: list[str]
    ground_truth: str
    faithfulness: float
    answer_relevancy: float
    context_precision: float
    context_recall: float

    @property
    def avg_score(self) -> float:
        return (
            self.faithfulness
            + self.answer_relevancy
            + self.context_precision
            + self.context_recall
        ) / 4

    @property
    def worst_metric(self) -> str:
        scores = {
            "faithfulness": self.faithfulness,
            "answer_relevancy": self.answer_relevancy,
            "context_precision": self.context_precision,
            "context_recall": self.context_recall,
        }
        return min(scores, key=scores.get)


def load_test_set(path: str = TEST_SET_PATH) -> list[dict]:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def evaluate_ragas(
    questions: list[str],
    answers: list[str],
    contexts: list[list[str]],
    ground_truths: list[str],
) -> dict:
    per_question: list[EvalResult] = []
    for question, answer, ctxs, ground_truth in zip(questions, answers, contexts, ground_truths):
        joined_context = " ".join(ctxs or [])
        faithfulness = max(
            0.0,
            min(
                1.0,
                0.7 * _overlap_ratio(answer, joined_context) + 0.3 * _overlap_ratio(answer, ground_truth),
            ),
        )
        answer_relevancy = max(
            0.0,
            min(
                1.0,
                0.4 * _overlap_ratio(question, answer) + 0.6 * _overlap_ratio(answer, ground_truth),
            ),
        )
        context_precision = max(0.0, min(1.0, _overlap_ratio(joined_context, ground_truth)))
        context_recall = max(0.0, min(1.0, _overlap_ratio(ground_truth, joined_context)))
        per_question.append(
            EvalResult(
                question=question,
                answer=answer,
                contexts=list(ctxs or []),
                ground_truth=ground_truth,
                faithfulness=round(faithfulness, 4),
                answer_relevancy=round(answer_relevancy, 4),
                context_precision=round(context_precision, 4),
                context_recall=round(context_recall, 4),
            )
        )

    def avg(field_name: str) -> float:
        if not per_question:
            return 0.0
        return round(sum(getattr(item, field_name) for item in per_question) / len(per_question), 4)

    return {
        "faithfulness": avg("faithfulness"),
        "answer_relevancy": avg("answer_relevancy"),
        "context_precision": avg("context_precision"),
        "context_recall": avg("context_recall"),
        "per_question": per_question,
    }


def failure_analysis(results: list[EvalResult], bottom_n: int = 10) -> list[dict]:
    failures: list[dict] = []
    for rank, result in enumerate(sorted(results, key=lambda item: item.avg_score)[:bottom_n], start=1):
        diagnosis, suggested_fix = DIAGNOSTIC_TREE[result.worst_metric]
        failures.append(
            {
                "rank": rank,
                "question": result.question,
                "avg_score": round(result.avg_score, 4),
                "worst_metric": result.worst_metric,
                "diagnosis": diagnosis,
                "suggested_fix": suggested_fix,
            }
        )
    return failures


def save_report(results: dict, failures: list[dict], path: str = "report.json") -> None:
    payload = dict(results)
    payload["failures"] = failures
    per_question = payload.get("per_question", [])
    payload["per_question"] = [asdict(item) if isinstance(item, EvalResult) else item for item in per_question]
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
