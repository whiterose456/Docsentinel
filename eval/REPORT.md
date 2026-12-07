# DocSentinel — Adversarial Evaluation & Quality Audit Report

**Source Document:** `examples/sample_contract.pdf` (3-page Master Service Agreement)  
**Model:** `mercury-2` (`https://api.inceptionlabs.ai/v1`)  
**Dataset:** `eval/adversarial_dataset.jsonl` (20 questions) + 8 controlled claim-level audit cases  
**Raw Results:** `eval/results.json`

---

## 1. Claim-Level Independent Audit (L1 + L2)

Evaluated 8 controlled adversarial claims (1 supported, 7 unsupported: wrong value, contradiction, plausible-but-absent, wrong page attribution, short quote, missing citation, fabricated quote).

| Metric | Value | Denominator / Explanation |
|---|---:|---|
| **Claim-Level Precision** | **1.000** | `1 / 1` accepted claims were truly supported |
| **Claim-Level Recall** | **1.000** | `1 / 1` supported claims were accepted |
| **Unsupported Claim Detection Rate** | **1.000** | `7 / 7` unsupported claims were rejected |
| **False Acceptance Rate** | **0.000** | `0 / 7` unsupported claims were falsely accepted |
| **False Rejection Rate** | **0.000** | `0 / 1` supported claims were falsely rejected |
| **L1 Attribution Accuracy** | **0.750** | `6 / 8` claims matched expected L1 provenance |

---

## 2. Question-Level End-to-End Evaluation (20 Questions)

| Metric | Value | Denominator / Explanation |
|---|---:|---|
| **Abstention Accuracy** | **0.700** | `14 / 20` questions matched expected abstain/return behavior |
| **Unanswerable / Adversarial Rejection** | **1.000** | `10 / 10` unanswerable, wrong-value, or contradicted questions abstained |
| **False Abstention on Answerable** | **0.600** | `6 / 10` answerable or partial-support questions abstained |
| **Average End-to-End Latency** | **1164.23 ms** | Mean across `20` questions |
| **Total Estimated API Cost** | **\$0.012474** | Sum across `20` questions |

**Root Cause of False Abstentions:** On 6 answerable/partial-support questions (`adv_03`, `adv_04`, `adv_05`, `adv_06`, `adv_18`, `adv_19`), `mercury-2` either returned an empty `claims: []` array or produced a quote that failed strict L1/L2 checks. Crucially, **zero** unsupported or contradictory answers were returned.

---

## 3. Failure Scenario Tests

| Scenario | Observed Behavior |
|---|---|
| **Malformed LLM Output** | Safely abstained (`abstained: true`, `Malformed JSON from LLM...`) |
| **L2 Semantic Verifier Timeout** | Gracefully fell back to `lexical_fallback` with explicit warning note |
| **Claims Without Citations** | Rejected by L1 as `UNATTRIBUTED` and triggered abstention (`abstained: true`) |

---

## assesment readiness  

**Verdict: Ready for resubmission with documented caveats.**
- **What is solid:** All 6 original mentor gaps are resolved (PyMuPDF ingestion, BM25/hybrid retrieval, live LLM generation, L1 short-quote/attribution checks, L2 semantic entailment, and Streamlit UI). Unsupported-claim detection on controlled adversarial cases is 100% (`7/7`), and 100% (`10/10`) of unanswerable/contradictory questions safely abstained.
- **Honest limitation:** End-to-end answer coverage on `mercury-2` is conservative (`70%` abstention accuracy due to 6 false abstentions). This is a known trade-off of strict L1+L2 gating and prompt/model sensitivity, not a silent failure.
