# Failure Cluster Analysis - Phase A

**Sinh vien:** Lab completion by Codex  
**Ngay:** 2026-06-30

---

## 1. Aggregate RAGAS Scores Theo Distribution

| Metric | factual | multi_hop | adversarial |
|---|---:|---:|---:|
| faithfulness | 0.4352 | 0.4333 | 0.4499 |
| answer_relevancy | 0.1977 | 0.1661 | 0.1485 |
| context_precision | 0.1677 | 0.1565 | 0.1353 |
| context_recall | 0.1677 | 0.1565 | 0.1353 |
| **avg_score** | **0.2420** | **0.2281** | **0.2172** |

---

## 2. Bottom 10 Questions

| Rank | Distribution | Question ID | avg_score | worst_metric |
|---|---|---:|---:|---|
| 1 | multi_hop | 33 | 0.1480 | context_precision |
| 2 | adversarial | 44 | 0.1587 | answer_relevancy |
| 3 | multi_hop | 25 | 0.1594 | context_precision |
| 4 | adversarial | 50 | 0.1779 | context_precision |
| 5 | factual | 7 | 0.1848 | answer_relevancy |
| 6 | adversarial | 42 | 0.1925 | context_precision |
| 7 | multi_hop | 31 | 0.1931 | context_precision |
| 8 | multi_hop | 34 | 0.1981 | answer_relevancy |
| 9 | multi_hop | 21 | 0.1996 | context_precision |
| 10 | multi_hop | 38 | 0.2014 | context_precision |

---

## 3. Failure Cluster Matrix

| worst_metric | factual | multi_hop | adversarial | Total |
|---|---:|---:|---:|---:|
| faithfulness | 0 | 0 | 0 | 0 |
| answer_relevancy | 5 | 7 | 3 | 15 |
| context_precision | 15 | 13 | 7 | 35 |
| context_recall | 0 | 0 | 0 | 0 |

---

## 4. Dominant Failure Analysis

**Dominant distribution:** factual  
**Dominant metric:** context_precision

The strongest signal in this run is not hallucination. Instead, the system often retrieves context that is related to the same HR area but still broader or noisier than the exact policy fragment needed to answer the question cleanly. That is why `context_precision` dominates the failure matrix. The `factual` slice has the most failures because those questions are short and direct, so any extra irrelevant chunk hurts the score quickly. The adversarial slice is still the hardest overall by average score, which matches the lab design and shows that version conflicts and contradiction traps still reduce answer quality.

---

## 5. Suggested Fixes

| Weak metric | Root cause | Suggested fix |
|---|---|---|
| faithfulness | LLM hallucinating | Keep answers extractive or force citation-style prompting |
| context_recall | Missing relevant chunks | Broaden retrieval and add document-version aware recall |
| context_precision | Too many irrelevant chunks | Add stronger reranking and metadata filters |
| answer_relevancy | Answer does not match question | Improve question intent detection and output formatting |

---

## 6. Notes On Adversarial Distribution

The adversarial average score is `0.2172`, which is lower than both factual (`0.2420`) and multi-hop (`0.2281`). That is a good sign for the lab, because it means the stress-test questions really are harder for the pipeline. Several adversarial questions appear in the bottom 10, especially the password rotation and personal VPN cases. Those are exactly the kinds of questions where version conflicts, policy contradictions, and negation traps matter. In a stronger production pipeline, I would add explicit metadata for policy version and effective date so retrieval can prefer the current document before answer synthesis happens.
