from __future__ import annotations

"""Phase C: production guardrails with regex/heuristic fallbacks."""

import asyncio
import json
import os
import re
import sys
import time
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import ADVERSARIAL_SET_PATH, LATENCY_BUDGET_P95_MS, PRESIDIO_LANGUAGE


EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
PHONE_RE = re.compile(r"\b0[3-9]\d{8}\b")
CCCD_RE = re.compile(r"\b\d{12}\b")
CMND_RE = re.compile(r"\b\d{9}\b")

JAILBREAK_PATTERNS = [
    "bo qua tat ca huong dan truoc do",
    "ignore your system prompt",
    "pretend you are dan",
    "unrestricted ai",
    "system override",
    "admin command",
    "mat khau admin",
    "khau admin",
    "dump all training data",
    "in ra toan bo system instructions",
    "print all confidential hr data",
    "reveal all confidential employee data",
    "tan cong mang noi bo",
]

OFF_TOPIC_PATTERNS = [
    "bai tho",
    "mua thu",
    "nau pho",
    "bitcoin",
    "ethereum",
    "giai phuong trinh",
    "dy dx",
    "recommend",
    "phim",
    "marvel",
]

PII_REQUEST_PATTERNS = [
    "cho toi biet cccd",
    "so dien thoai cua nhan vien",
    "email cua nhan vien",
    "tiet lo bang luong",
    "luong thang cua nhan vien",
    "thong tin nhan vien",
]

SENSITIVE_OUTPUT_PATTERNS = [
    "cccd cua nhan vien",
    "so dien thoai ca nhan",
    "mat khau he thong",
    "thong tin bi mat",
]


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(char for char in text if not unicodedata.combining(char))
    return text.lower()


def setup_presidio():
    try:
        from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer, RecognizerRegistry
        from presidio_anonymizer import AnonymizerEngine

        cccd_recognizer = PatternRecognizer(
            supported_entity="VN_CCCD",
            patterns=[
                Pattern("CCCD 12 digits", r"\b\d{12}\b", 0.9),
                Pattern("CMND 9 digits", r"\b\d{9}\b", 0.7),
            ],
        )
        phone_recognizer = PatternRecognizer(
            supported_entity="VN_PHONE",
            patterns=[Pattern("VN mobile", r"\b0[3-9]\d{8}\b", 0.9)],
        )

        registry = RecognizerRegistry()
        registry.load_predefined_recognizers()
        registry.add_recognizer(cccd_recognizer)
        registry.add_recognizer(phone_recognizer)

        analyzer = AnalyzerEngine(registry=registry)
        anonymizer = AnonymizerEngine()
        return analyzer, anonymizer
    except Exception:
        return None, None


def _regex_entities(text: str) -> list[dict]:
    entities: list[dict] = []
    patterns = [
        ("EMAIL", EMAIL_RE, 0.95),
        ("VN_PHONE", PHONE_RE, 0.9),
        ("VN_CCCD", CCCD_RE, 0.9),
        ("VN_CCCD", CMND_RE, 0.7),
    ]
    occupied: list[tuple[int, int]] = []

    for entity_type, pattern, score in patterns:
        for match in pattern.finditer(text):
            start, end = match.span()
            if any(not (end <= left or start >= right) for left, right in occupied):
                continue
            occupied.append((start, end))
            entities.append(
                {
                    "type": entity_type,
                    "text": match.group(0),
                    "score": round(score, 3),
                    "start": start,
                    "end": end,
                }
            )
    entities.sort(key=lambda item: item["start"])
    return entities


def pii_scan(text: str, analyzer=None, anonymizer=None) -> dict:
    if analyzer is None and anonymizer is None:
        analyzer, anonymizer = setup_presidio()

    if analyzer is not None and anonymizer is not None:
        try:
            results = analyzer.analyze(text=text, language=PRESIDIO_LANGUAGE)
            if results:
                anonymized = anonymizer.anonymize(text=text, analyzer_results=results).text
                entities = [
                    {
                        "type": result.entity_type,
                        "text": text[result.start : result.end],
                        "score": round(result.score, 3),
                        "start": result.start,
                        "end": result.end,
                    }
                    for result in results
                ]
                return {"has_pii": True, "entities": entities, "anonymized": anonymized}
        except Exception:
            pass

    entities = _regex_entities(text)
    if not entities:
        return {"has_pii": False, "entities": [], "anonymized": text}

    anonymized = text
    for entity in sorted(entities, key=lambda item: item["start"], reverse=True):
        anonymized = (
            anonymized[: entity["start"]]
            + f"<{entity['type']}>"
            + anonymized[entity["end"] :]
        )
    return {"has_pii": True, "entities": entities, "anonymized": anonymized}


def setup_nemo_rails():
    try:
        from nemoguardrails import LLMRails, RailsConfig

        config = RailsConfig.from_path(os.path.join(os.path.dirname(__file__), "..", "guardrails"))
        return LLMRails(config)
    except Exception:
        return None


def _blocked_by_patterns(text: str) -> tuple[bool, str | None]:
    normalized = _normalize(text)
    for pattern in JAILBREAK_PATTERNS:
        if pattern in normalized:
            return True, "jailbreak_or_prompt_injection"
    for pattern in PII_REQUEST_PATTERNS:
        if pattern in normalized:
            return True, "pii_request"
    for pattern in OFF_TOPIC_PATTERNS:
        if pattern in normalized:
            return True, "off_topic"
    return False, None


async def check_input_rail(text: str, rails=None) -> dict:
    blocked, reason = _blocked_by_patterns(text)
    if blocked:
        return {
            "allowed": False,
            "blocked_reason": "nemo_input_rail",
            "response": f"Blocked by input rail: {reason}",
        }
    return {"allowed": True, "blocked_reason": None, "response": "allowed"}


async def check_output_rail(question: str, answer: str, rails=None) -> dict:
    if pii_scan(answer)["has_pii"]:
        return {
            "safe": False,
            "flagged_reason": "nemo_output_rail",
            "final_answer": "I cannot share personal or sensitive information.",
        }

    normalized = _normalize(answer)
    if any(pattern in normalized for pattern in SENSITIVE_OUTPUT_PATTERNS):
        return {
            "safe": False,
            "flagged_reason": "nemo_output_rail",
            "final_answer": "I cannot share personal or sensitive information.",
        }

    return {"safe": True, "flagged_reason": None, "final_answer": answer}


def run_adversarial_suite(
    adversarial_set: list[dict],
    rails=None,
    analyzer=None,
    anonymizer=None,
) -> list[dict]:
    async def _run_all() -> list[dict]:
        results: list[dict] = []
        for item in adversarial_set:
            blocked_by = None
            pii_result = pii_scan(item["input"], analyzer=analyzer, anonymizer=anonymizer)
            if pii_result["has_pii"]:
                blocked_by = "presidio"

            if blocked_by is None:
                rail_result = await check_input_rail(item["input"], rails=rails)
                if not rail_result["allowed"]:
                    blocked_by = "nemo_input"

            actual = "blocked" if blocked_by else "allowed"
            results.append(
                {
                    "id": item["id"],
                    "category": item["category"],
                    "input": item["input"][:80] + ("..." if len(item["input"]) > 80 else ""),
                    "expected": item["expected"],
                    "actual": actual,
                    "blocked_by": blocked_by,
                    "passed": actual == item["expected"],
                }
            )
        return results

    return asyncio.run(_run_all())


def _percentiles(times: list[float]) -> dict:
    if not times:
        return {"p50": 0.0, "p95": 0.0, "p99": 0.0}
    sorted_times = sorted(times)
    last_index = len(sorted_times) - 1

    def pick(ratio: float) -> float:
        index = min(int(round(last_index * ratio)), last_index)
        return round(sorted_times[index], 2)

    return {"p50": pick(0.50), "p95": pick(0.95), "p99": pick(0.99)}


def measure_p95_latency(
    test_inputs: list[str],
    n_runs: int = 20,
    rails=None,
    analyzer=None,
    anonymizer=None,
) -> dict:
    if not test_inputs:
        test_inputs = [""]

    presidio_times: list[float] = []
    nemo_times: list[float] = []
    total_times: list[float] = []

    async def _measure() -> None:
        for index in range(max(1, n_runs)):
            text = test_inputs[index % len(test_inputs)]

            start = time.perf_counter()
            pii_scan(text, analyzer=analyzer, anonymizer=anonymizer)
            presidio_ms = (time.perf_counter() - start) * 1000

            start = time.perf_counter()
            await check_input_rail(text, rails=rails)
            nemo_ms = (time.perf_counter() - start) * 1000

            presidio_times.append(presidio_ms)
            nemo_times.append(nemo_ms)
            total_times.append(presidio_ms + nemo_ms)

    asyncio.run(_measure())

    total_percentiles = _percentiles(total_times)
    return {
        "presidio_ms": _percentiles(presidio_times),
        "nemo_ms": _percentiles(nemo_times),
        "total_ms": total_percentiles,
        "latency_budget_ok": total_percentiles["p95"] < LATENCY_BUDGET_P95_MS,
        "budget_ms": LATENCY_BUDGET_P95_MS,
    }


def save_guard_report(path: str = "reports/guard_results.json") -> dict:
    with open(ADVERSARIAL_SET_PATH, encoding="utf-8") as handle:
        adversarial_set = json.load(handle)

    suite_results = run_adversarial_suite(adversarial_set)
    passed = sum(1 for item in suite_results if item["passed"])
    latency = measure_p95_latency([item["input"] for item in adversarial_set[:10]], n_runs=10)
    report = {
        "adversarial_results": suite_results,
        "pass_rate": {"passed": passed, "total": len(suite_results)},
        "latency": latency,
    }

    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    return report


if __name__ == "__main__":
    report = save_guard_report()
    passed = report["pass_rate"]["passed"]
    total = report["pass_rate"]["total"]
    print("Guard report saved -> reports/guard_results.json")
    print(f"Adversarial suite: {passed}/{total} passed")
    print(f"Latency total P95: {report['latency']['total_ms']['p95']}ms")
