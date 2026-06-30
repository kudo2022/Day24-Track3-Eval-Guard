# LLM Judge Bias Report - Phase B

**Sinh vien:** Lab completion by Codex  
**Ngay:** 2026-06-30  
**Judge model label:** gpt-4o-mini (local heuristic fallback for this repo run)

---

## 1. Pairwise Judge Results

| # | Question Summary | Winner | Reasoning |
|---|---|---|---|
| 1 | Marriage leave | A | Answer A covers more question terms and policy detail |
| 2 | Approval for 55 million purchase | A | Answer A is still closer to the question than the blank fallback |
| 3 | Tet bonus minimum | A | Answer A provides the needed policy fact |
| 4 | Senior employee leave plus salary range | A | Answer A carries both leave and compensation details |
| 5 | Training reimbursement after 8 months | A | Answer A states the repayment amount directly |

---

## 2. Swap-And-Average Results

| # | Pass 1 Winner | Pass 2 Winner | Final | Position Consistent? |
|---|---|---|---|---|
| 1 | A | A | A | Yes |
| 2 | A | A | A | Yes |
| 3 | A | A | A | Yes |
| 4 | A | A | A | Yes |
| 5 | A | A | A | Yes |

**Position bias rate:** 0.0%

---

## 3. Cohen's Kappa Analysis

**Human labels:** 10 examples from `human_labels_10q.json`  
**Judge labels:** `[1, 0, 1, 1, 1, 1, 1, 1, 1, 0]`

| Question ID | Human Label | Judge Label | Agree? |
|---|---:|---:|---|
| 1 | 1 | 1 | Yes |
| 5 | 0 | 0 | Yes |
| 12 | 1 | 1 | Yes |
| 21 | 1 | 1 | Yes |
| 23 | 1 | 1 | Yes |
| 29 | 0 | 1 | No |
| 33 | 1 | 1 | Yes |
| 41 | 0 | 1 | No |
| 46 | 1 | 1 | Yes |
| 50 | 0 | 0 | Yes |

**Cohen's kappa:** 0.5455  
**Interpretation:** moderate agreement

---

## 4. Verbosity Bias

- A wins and A is longer: 3 / 5 decisive cases
- B wins and B is longer: 0 / 5 decisive cases
- Verbosity bias rate: 60%

The judge is not showing position bias in this sample, but it does show a mild tendency to reward longer answers when they also sound more detailed. That is a common failure mode for heuristic and LLM judges alike, because verbosity often looks like confidence and coverage even when it does not improve correctness.

---

## 5. Overall Notes

The kappa score is below the `0.6` bonus target, so this judge should not be treated as a standalone source of truth. It is still useful as a fast screening layer, especially with swap-and-average enabled, but human spot checks remain important for edge cases. The two disagreements in this run also make sense: questions about approval thresholds and current policy versions are exactly where shallow lexical scoring tends to overestimate answer quality. If you later connect a real hosted judge model, keep the same JSON contract but replace the local scoring function with a stronger rubric-based prompt.
