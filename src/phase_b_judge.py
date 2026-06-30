from __future__ import annotations

"""Phase B: heuristic LLM-as-judge workflow used for local lab completion."""

from dataclasses import asdict, dataclass, field
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import HUMAN_LABELS_PATH, JUDGE_MODEL


@dataclass
class JudgeResult:
    question: str
    answer_a: str
    answer_b: str
    winner_pass1: str
    winner_pass2: str
    final_winner: str
    reasoning_pass1: str
    reasoning_pass2: str
    position_consistent: bool
    scores_pass1: dict = field(default_factory=dict)
    scores_pass2: dict = field(default_factory=dict)


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.lower()))


def _answer_score(question: str, answer: str) -> float:
    question_terms = {token for token in _tokens(question) if len(token) > 2}
    answer_terms = _tokens(answer)
    if not answer_terms:
        return 0.0

    overlap = len(question_terms & answer_terms) / max(len(question_terms), 1)
    detail = min(len(answer_terms) / max(len(question_terms) * 2, 6), 1.0)
    has_numeric_detail = 1.0 if re.search(r"\d", answer) else 0.0
    negation_match = 1.0 if ("khong" in question.lower() and "khong" in answer.lower()) else 0.0
    score = 0.45 * overlap + 0.25 * detail + 0.2 * has_numeric_detail + 0.1 * negation_match
    return round(min(score, 1.0), 4)


def pairwise_judge(question: str, answer_a: str, answer_b: str) -> dict:
    score_a = _answer_score(question, answer_a)
    score_b = _answer_score(question, answer_b)
    delta = round(abs(score_a - score_b), 4)

    if delta < 0.08:
        return {
            "winner": "tie",
            "reasoning": "",
            "scores": {"A": score_a, "B": score_b},
        }

    winner = "A" if score_a > score_b else "B"
    loser = "B" if winner == "A" else "A"
    reasoning = (
        f"Answer {winner} covers more question terms and policy detail than answer {loser}."
    )
    return {
        "winner": winner,
        "reasoning": reasoning,
        "scores": {"A": score_a, "B": score_b},
    }


def swap_and_average(question: str, answer_a: str, answer_b: str) -> JudgeResult:
    pass1 = pairwise_judge(question, answer_a, answer_b)
    pass2_raw = pairwise_judge(question, answer_b, answer_a)

    swap_map = {"A": "B", "B": "A", "tie": "tie"}
    winner_pass2 = swap_map[pass2_raw["winner"]]

    final_winner = pass1["winner"] if pass1["winner"] == winner_pass2 else "tie"
    position_consistent = pass1["winner"] == winner_pass2

    return JudgeResult(
        question=question,
        answer_a=answer_a,
        answer_b=answer_b,
        winner_pass1=pass1["winner"],
        winner_pass2=winner_pass2,
        final_winner=final_winner,
        reasoning_pass1=pass1["reasoning"],
        reasoning_pass2=pass2_raw["reasoning"],
        position_consistent=position_consistent,
        scores_pass1=pass1["scores"],
        scores_pass2={
            "A": pass2_raw["scores"]["B"],
            "B": pass2_raw["scores"]["A"],
        },
    )


def cohen_kappa(judge_labels: list[int], human_labels: list[int]) -> float:
    if len(judge_labels) != len(human_labels):
        raise ValueError("judge_labels and human_labels must have the same length")
    if not judge_labels:
        return 0.0

    total = len(judge_labels)
    observed = sum(judge == human for judge, human in zip(judge_labels, human_labels)) / total
    judge_pos = judge_labels.count(1) / total
    human_pos = human_labels.count(1) / total
    judge_neg = judge_labels.count(0) / total
    human_neg = human_labels.count(0) / total
    expected = judge_pos * human_pos + judge_neg * human_neg

    if expected == 1:
        return 1.0 if observed == 1 else 0.0
    return round((observed - expected) / (1 - expected), 4)


def bias_report(judge_results: list[JudgeResult]) -> dict:
    total = len(judge_results)
    if total == 0:
        return {
            "total_judged": 0,
            "position_bias_rate": 0.0,
            "verbosity_bias": 0.0,
            "position_bias_count": 0,
            "verbosity_details": {"a_wins_a_longer": 0, "b_wins_b_longer": 0, "total_decisive": 0},
            "interpretation": "No judge results to analyze.",
        }

    position_bias_count = sum(1 for result in judge_results if not result.position_consistent)
    position_bias_rate = position_bias_count / total

    a_wins_a_longer = sum(
        1
        for result in judge_results
        if result.final_winner == "A" and len(result.answer_a) > len(result.answer_b)
    )
    b_wins_b_longer = sum(
        1
        for result in judge_results
        if result.final_winner == "B" and len(result.answer_b) > len(result.answer_a)
    )
    decisive = sum(1 for result in judge_results if result.final_winner != "tie")
    verbosity_bias = (
        (a_wins_a_longer + b_wins_b_longer) / decisive if decisive > 0 else 0.0
    )

    interpretation = (
        "Position bias is noticeable; swap-and-average should remain enabled."
        if position_bias_rate > 0.3
        else "Position bias is low; the heuristic judge is reasonably stable."
    )
    return {
        "total_judged": total,
        "position_bias_rate": round(position_bias_rate, 3),
        "position_bias_count": position_bias_count,
        "verbosity_bias": round(verbosity_bias, 3),
        "verbosity_details": {
            "a_wins_a_longer": a_wins_a_longer,
            "b_wins_b_longer": b_wins_b_longer,
            "total_decisive": decisive,
        },
        "interpretation": interpretation,
    }


def _judge_label_from_answer(question: str, answer: str) -> int:
    return 1 if _answer_score(question, answer) >= 0.33 else 0


def _build_demo_pairs(human_data: list[dict]) -> list[JudgeResult]:
    results: list[JudgeResult] = []
    for item in human_data[:5]:
        baseline = "Khong tim thay thong tin ro rang cho cau hoi nay."
        results.append(swap_and_average(item["question"], item["model_answer"], baseline))
    return results


def save_judge_report(path: str = "reports/judge_results.json") -> dict:
    with open(HUMAN_LABELS_PATH, encoding="utf-8") as handle:
        human_data = json.load(handle)

    human_labels = [item["human_label"] for item in human_data]
    judge_labels = [_judge_label_from_answer(item["question"], item["model_answer"]) for item in human_data]
    sample_pairs = _build_demo_pairs(human_data)
    report = {
        "model": JUDGE_MODEL,
        "judge_labels": judge_labels,
        "human_labels": human_labels,
        "cohen_kappa": cohen_kappa(judge_labels, human_labels),
        "bias_report": bias_report(sample_pairs),
        "sample_pairwise": [asdict(item) for item in sample_pairs],
    }

    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    return report


if __name__ == "__main__":
    report = save_judge_report()
    print(f"Judge report saved -> reports/judge_results.json")
    print(f"Cohen's kappa: {report['cohen_kappa']:.3f}")
    print(f"Bias report: {report['bias_report']}")
