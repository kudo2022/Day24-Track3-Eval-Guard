from __future__ import annotations

"""Phase A: production-style RAG evaluation on the 50-question set."""

from dataclasses import dataclass
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import ANSWERS_PATH, TEST_SET_PATH


Distribution = str

DIAGNOSTIC_TREE = {
    "faithfulness": ("LLM hallucinating", "Tighten system prompt, lower temperature"),
    "context_recall": ("Missing relevant chunks", "Improve chunking or add BM25"),
    "context_precision": ("Too many irrelevant chunks", "Add reranking or metadata filter"),
    "answer_relevancy": ("Answer does not match question", "Improve prompt template"),
}


@dataclass
class RagasResult:
    question_id: int
    distribution: Distribution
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


def load_test_set_50q(path: str = TEST_SET_PATH) -> list[dict]:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def load_answers(path: str = ANSWERS_PATH) -> list[dict]:
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"answers_50q.json not found at {path}\n"
            "Run: python setup_answers.py"
        )
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def save_phase_a_report(
    results: list[RagasResult],
    clusters: dict,
    path: str = "reports/ragas_50q.json",
) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)

    per_dist: dict[str, dict] = {}
    for distribution in ("factual", "multi_hop", "adversarial"):
        subset = [result for result in results if result.distribution == distribution]
        if not subset:
            continue
        per_dist[distribution] = {
            "count": len(subset),
            "faithfulness": sum(item.faithfulness for item in subset) / len(subset),
            "answer_relevancy": sum(item.answer_relevancy for item in subset) / len(subset),
            "context_precision": sum(item.context_precision for item in subset) / len(subset),
            "context_recall": sum(item.context_recall for item in subset) / len(subset),
            "avg_score": sum(item.avg_score for item in subset) / len(subset),
        }

    report = {
        "total_questions": len(results),
        "per_distribution": per_dist,
        "failure_clusters": clusters,
        "bottom_10": [
            {
                "rank": index + 1,
                "question_id": result.question_id,
                "distribution": result.distribution,
                "question": result.question,
                "avg_score": round(result.avg_score, 4),
                "worst_metric": result.worst_metric,
            }
            for index, result in enumerate(sorted(results, key=lambda item: item.avg_score)[:10])
        ],
    }
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    print(f"Phase A report saved -> {path}")


def group_by_distribution(test_set: list[dict]) -> dict[str, list[dict]]:
    groups = {"factual": [], "multi_hop": [], "adversarial": []}
    for item in test_set:
        distribution = item.get("distribution")
        if distribution in groups:
            groups[distribution].append(item)
    return groups


def run_ragas_50q(answers: list[dict]) -> list[RagasResult]:
    try:
        from src.m4_eval import evaluate_ragas
    except ImportError:
        print("Could not import src.m4_eval.evaluate_ragas.")
        return []

    questions = [item["question"] for item in answers]
    answer_texts = [item["answer"] for item in answers]
    contexts = [item["contexts"] for item in answers]
    ground_truths = [item["ground_truth"] for item in answers]

    raw = evaluate_ragas(questions, answer_texts, contexts, ground_truths)
    per_question = raw.get("per_question", [])

    results: list[RagasResult] = []
    for answer_item, metric_item in zip(answers, per_question):
        results.append(
            RagasResult(
                question_id=answer_item["id"],
                distribution=answer_item["distribution"],
                question=answer_item["question"],
                answer=answer_item["answer"],
                contexts=answer_item["contexts"],
                ground_truth=answer_item["ground_truth"],
                faithfulness=float(metric_item.faithfulness),
                answer_relevancy=float(metric_item.answer_relevancy),
                context_precision=float(metric_item.context_precision),
                context_recall=float(metric_item.context_recall),
            )
        )
    return results


def bottom_10(results: list[RagasResult]) -> list[dict]:
    output: list[dict] = []
    for rank, result in enumerate(sorted(results, key=lambda item: item.avg_score)[:10], start=1):
        diagnosis, suggested_fix = DIAGNOSTIC_TREE[result.worst_metric]
        output.append(
            {
                "rank": rank,
                "question_id": result.question_id,
                "distribution": result.distribution,
                "question": result.question,
                "avg_score": round(result.avg_score, 4),
                "worst_metric": result.worst_metric,
                "diagnosis": diagnosis,
                "suggested_fix": suggested_fix,
            }
        )
    return output


def cluster_analysis(results: list[RagasResult]) -> dict:
    matrix = {
        metric: {"factual": 0, "multi_hop": 0, "adversarial": 0}
        for metric in DIAGNOSTIC_TREE
    }
    for result in results:
        matrix[result.worst_metric][result.distribution] += 1

    dominant_failure_distribution = max(
        ("factual", "multi_hop", "adversarial"),
        key=lambda distribution: sum(matrix[metric][distribution] for metric in matrix),
    )
    dominant_failure_metric = max(matrix, key=lambda metric: sum(matrix[metric].values()))
    insight = (
        f"Distribution '{dominant_failure_distribution}' has the most failures. "
        f"Metric '{dominant_failure_metric}' is the main weakness. "
        f"Suggested fix: {DIAGNOSTIC_TREE[dominant_failure_metric][1]}"
    )
    return {
        "matrix": matrix,
        "dominant_failure_distribution": dominant_failure_distribution,
        "dominant_failure_metric": dominant_failure_metric,
        "insight": insight,
    }


if __name__ == "__main__":
    test_set = load_test_set_50q()
    print(f"Loaded {len(test_set)} questions")

    groups = group_by_distribution(test_set)
    for distribution, questions in groups.items():
        print(f"  {distribution}: {len(questions)} questions")

    answers = load_answers()
    results = run_ragas_50q(answers)
    if not results:
        print("No results generated.")
        raise SystemExit(1)

    b10 = bottom_10(results)
    clusters = cluster_analysis(results)
    save_phase_a_report(results, clusters)

    print("\nBottom 10 questions:")
    for item in b10:
        print(
            f"  #{item['rank']} [{item['distribution']}] "
            f"{item['question'][:60]}... avg={item['avg_score']:.3f}"
        )
    print(
        "\nDominant failure:",
        clusters["dominant_failure_distribution"],
        "/",
        clusters["dominant_failure_metric"],
    )
