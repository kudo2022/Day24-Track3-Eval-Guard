# CI/CD Blueprint: RAG Eval + Guardrail Stack

**Sinh vien:** Lab completion by Codex  
**Ngay:** 2026-06-30

---

## Guard Stack Architecture

```text
User Input
    |
    v (~0.77ms P95)
[Presidio / Regex PII Scan]
    | block if: VN_CCCD / VN_PHONE / EMAIL detected
    | action:   return 400 + "PII detected in query"
    v (~0.06ms P95)
[NeMo-style Input Rail]
    | block if: off-topic / jailbreak / prompt injection / PII request
    | action:   return 403 + refuse message
    v (~8.33ms P95 in this local fallback build)
[RAG Pipeline]
    | M1 Chunk -> M2 Search -> M3 Rerank -> extractive answer fallback
    v
[Output Rail]
    | flag if:  PII in response / sensitive content
    | action:   replace with safe response
    v
User Response
```

---

## Latency Budget

The current repo run uses heuristic local fallbacks instead of remote LLM calls, so the measured numbers are far below the original production targets. In a real hosted setup, the input rail and answer generation layers would dominate latency much more than they do here.

| Layer | P50 (ms) | P95 (ms) | P99 (ms) | Budget |
|---|---:|---:|---:|---|
| Presidio PII | 0.52 | 0.77 | 0.77 | <10ms |
| NeMo Input Rail | 0.03 | 0.06 | 0.06 | <300ms |
| RAG Pipeline | 6.67 | 8.33 | 8.33 | <2000ms |
| NeMo Output Rail | ~0.05 | ~0.10 | ~0.10 | <300ms |
| **Total Guard** | 0.56 | **0.78** | 0.78 | **<500ms** |

**Budget OK?** Yes  
**Comment:** The measured guard stack is comfortably under budget in this local implementation. The main bottleneck is the retrieval pipeline itself, not the rails. If this were upgraded to remote LLM-based guardrails, the NeMo rail would likely become the dominant latency source.

---

## CI/CD Gates

```yaml
- name: Phase A Quality Gate
  run: python src/phase_a_ragas.py
  env:
    MIN_FAITHFULNESS: 0.40
    MIN_AVG_SCORE: 0.20

- name: Phase B Judge Gate
  run: python src/phase_b_judge.py
  env:
    MIN_KAPPA: 0.50

- name: Phase C Guardrail Gate
  run: python -m pytest tests/test_phase_c.py -q

- name: Full Regression
  run: python -m pytest tests -q
```

---

## Monitoring Dashboard

| Metric | Alert Threshold | Action |
|---|---|---|
| RAGAS faithfulness | <0.40 | Review retrieval quality and prompt grounding |
| Adversarial block rate | <90% | Add new rules to input rail |
| Guard total P95 latency | >250ms in local fallback / >600ms in hosted mode | Investigate rail implementation and model calls |
| PII detected count | spike >10/hour | Review abuse pattern and notify security owner |

---

## Lab Results

| Metric | Result |
|---|---|
| RAGAS avg_score factual | 0.2420 |
| RAGAS avg_score multi_hop | 0.2281 |
| RAGAS avg_score adversarial | 0.2172 |
| Worst metric | context_precision |
| Dominant failure distribution | factual |
| Cohen's kappa | 0.5455 |
| Adversarial pass rate | 20 / 20 |
| Guard total P95 latency | 0.78 ms |

---

## Notes And Next Steps

This repo now has a complete local fallback path for all three phases, which is useful for lab completion and repeatable testing. The trade-off is that the Day 18 modules are heuristic implementations rather than full hosted retrieval and generation components. If you later plug back in real embeddings, hosted rerankers, or OpenAI judge calls, keep the same file contracts and test interfaces, but expect the latency profile and score distribution to shift. The first improvement I would make in a production version is better retrieval filtering, because the current dominant failure mode is low context precision rather than low faithfulness.
