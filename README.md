# DocSentinel

**Evidence-first document QA and claim-level verification.**

DocSentinel ingests PDF documents, retrieves relevant passages, generates structured claim-and-quote answers via an OpenAI-compatible LLM, and verifies each claim through **L1 deterministic provenance checks** and **L2 semantic entailment** before returning an answer or abstaining.

![DocSentinel interface preview](docs/assets/demo-preview.svg)

---

## Architecture

```text
PDF Upload / File
        │
        ▼
[PyMuPDF Ingestion] ──► Page-aware overlapping chunks (doc_id, page, char_start, char_end)
        │
        ▼
[HybridRetriever] ────► BM25 (BM25Okapi) + RRF (optional dense embeddings via embed_fn)
        │
        ▼
[LLMGenerator] ───────► Baseline RAG prose  OR  Structured JSON (claims + quote + chunk_id)
        │
        ▼
[L1 Verifier] ────────► QUOTE_VERIFIED | QUOTE_TOO_SHORT | MISATTRIBUTED | QUOTE_NOT_FOUND | UNATTRIBUTED
        │
        ▼ (only L1-verified claims proceed)
[L2 Entailment] ──────► SUPPORTED | CONTRADICTED | INSUFFICIENT (LLM NLI, with lexical fallback)
        │
        ▼
[Abstention Gate] ────► RETURN_VERIFIED (filtered supported claims)  OR  ABSTAIN + JSON Audit
```

---

## Implemented Capabilities

1. **PDF Ingestion & Page-Aware Chunking (`src/docsentinel/ingestion.py`):**
   - Extracts text per page using `pymupdf` (`ingest_pdf_bytes`, `ingest_pdf_file`).
   - Splits text into overlapping chunks (`chunk_size=800`, `chunk_overlap=150` by default) with stable `chunk_id` (`{doc_id}::p{page}::c{idx}`), `doc_id`, `page`, `char_start`, and `char_end`.
2. **Retrieval (`src/docsentinel/retrieval.py`):**
   - `HybridRetriever` uses `BM25Okapi` lexical retrieval and Reciprocal Rank Fusion (RRF) offline.
   - *Limitation:* Dense vector retrieval is supported when an `embed_fn` is passed, but `pipeline.py` currently runs BM25-only by default.
3. **OpenAI-Compatible LLM Generation (`src/docsentinel/generator.py`):**
   - Supports **Baseline RAG** (`generate_baseline`) and **Structured Claim+Quote RAG** (`generate_structured`) via the `openai` SDK (`OPENAI_API_KEY`, `OPENAI_BASE_URL`, `DOCSENTINEL_MODEL`).
   - Handles API errors, timeouts, and malformed JSON safely, returning `ABSTAIN` instead of crashing.
4. **L1 Quote & Provenance Verification (`src/docsentinel/verifier.py`):**
   - Normalizes formatting noise (`NFKC`, soft hyphens, curly quotes/dashes, whitespace, casefolding).
   - Verifies quote existence in the cited chunk (`QUOTE_VERIFIED`), detects quotes in other chunks (`MISATTRIBUTED`), rejects missing quotes/IDs (`QUOTE_NOT_FOUND`, `UNATTRIBUTED`), and rejects short/generic quotes (`QUOTE_TOO_SHORT`, default `< 20` chars or `< 4` words).
5. **L2 Semantic Entailment (`src/docsentinel/entailment.py`):**
   - Evaluates whether a `QUOTE_VERIFIED` quote semantically supports the claim (`SUPPORTED`, `CONTRADICTED`, `INSUFFICIENT`) using an LLM NLI judge.
   - *Limitation:* If no LLM client is available or the NLI call times out, it falls back to a deterministic lexical-overlap heuristic (`l2_method="lexical_fallback"`), which is explicitly marked as not a full semantic NLI judgment.
6. **End-to-End Pipeline & Logging (`src/docsentinel/pipeline.py`, `src/docsentinel/logging_utils.py`):**
   - Filters to supported claims (`RETURN_VERIFIED`) or abstains (`ABSTAIN`) when no claims pass L1 + L2, logging latency, token usage, and estimated cost.

---

## Installation & Setup

Requires Python 3.10+.

```bash
git clone https://github.com/whiterose456/Docsentinel.git
cd Docsentinel
python -m pip install -e .
python -m pip install -r requirements.txt
```

### Environment Variables

| Variable | Default | Description |
|---|---|---|
| `OPENAI_API_KEY` | *(none)* | Required for live LLM generation and LLM-based L2 NLI |
| `OPENAI_BASE_URL` | *(OpenAI default)* | Optional OpenAI-compatible base URL (e.g., `https://api.inceptionlabs.ai/v1`) |
| `DOCSENTINEL_MODEL` | `gpt-4o-mini` | Model ID (e.g., `gpt-4o-mini`, `mercury-2`) |
| `DOCSENTINEL_CHUNK_SIZE` | `800` | Character chunk size |
| `DOCSENTINEL_CHUNK_OVERLAP` | `150` | Character overlap between chunks |
| `DOCSENTINEL_TOP_K` | `5` | Number of retrieved chunks |
| `DOCSENTINEL_MIN_QUOTE_CHARS` | `20` | Minimum normalized quote length for L1 |
| `DOCSENTINEL_MIN_QUOTE_WORDS` | `4` | Minimum quote word count for L1 |
| `DOCSENTINEL_L2_ENABLED` | `true` | Enable L2 semantic entailment (`true`/`false`) |

---

## Usage

### Streamlit UI

```bash
streamlit run app.py
```

- **Tab 1 · Live PDF QA a(Baseline vs. Verified):** Upload a PDF, ask a question, and compare Baseline RAG against DocSentinel's L1+L2 verified output and claim-level audit.
- **Tab 2 · Deterministic L1 JSON Verifier:** Test L1 quote/provenance verification offline using built-in or custom JSON payloads.

### CLI

```bash
# Deterministic offline demo
python -m docsentinel demo

# Verify a structured JSON payload
python -m docsentinel verify --input examples/verification_case.json

# End-to-end PDF QA (requires OPENAI_API_KEY)
python -m docsentinel ask --pdf examples/sample_contract.pdf --question "When does the Master Service Agreement commence?"
```

---

## Evaluation & Results

Reproducible adversarial evaluation is in `eval/` using the synthetic 3-page `examples/sample_contract.pdf`:

```bash
python eval/run_adversarial.py
```

Measured results with `mercury-2` (`eval/results.json`, `eval/REPORT.md`):
- **Claim-Level Independent Audit (8 controlled adversarial claims):**
  - Precision: `1.000` (`1/1`) | Recall: `1.000` (`1/1`)
  - Unsupported Claim Detection Rate: `1.000` (`7/7`) | False Acceptance Rate: `0.000` (`0/7`)
  - L1 Attribution Accuracy: `0.750` (`6/8`)
- **Question-Level End-to-End (20 questions):**
  - Abstention Accuracy: `0.700` (`14/20` — `10/10` unanswerable/contradictory questions abstained; `6/10` answerable/partial questions falsely abstained)
  - Average Latency: `1164.23 ms` | Total Estimated Cost: `\$0.012474`

---

## Testing

```bash
pytest -v
```

All 22 unit and integration tests pass (`test_verifier.py`, `test_ingestion.py`, `test_retrieval.py`, `test_pipeline.py`).

## License

MIT.
