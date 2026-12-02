"""Interactive Streamlit app for DocSentinel: Live PDF QA + L1/L2 Verification."""
from __future__ import annotations

import html
import json
import os
import streamlit as st

from docsentinel.config import Settings
from docsentinel.demo import run_demo
from docsentinel.generator import LLMGenerator
from docsentinel.ingestion import ingest_pdf_bytes
from docsentinel.pipeline import run_baseline_qa, run_verified_qa
from docsentinel.verifier import verify_payload

st.set_page_config(page_title="DocSentinel | Evidence QA", page_icon="◈", layout="wide")
st.markdown(
    """<style>
.stApp{background:#0b1020;color:#e8edf8}[data-testid="stHeader"]{background:rgba(11,16,32,.85)}[data-testid="stSidebar"]{background:#10182b}
.hero{padding:1.25rem 1.5rem;border:1px solid #263653;border-radius:18px;background:linear-gradient(120deg,#14233d,#10182b);margin-bottom:1rem}
.eyebrow{color:#83b7ff;letter-spacing:.16em;font-size:.72rem;font-weight:700}.hero h1{margin:.25rem 0;color:#f4f7ff;font-size:2.15rem}.hero p{color:#b9c6dc;margin:0}
.panel{border:1px solid #263653;border-radius:14px;padding:1rem 1.1rem;background:#111b2e;margin:.5rem 0}
.tag{display:inline-block;border-radius:999px;padding:.22rem .65rem;font-size:.72rem;font-weight:700;letter-spacing:.04em}.good{color:#8ce0bd;background:#153a35}.bad{color:#ffb3a8;background:#482723}
.muted{color:#9eacc4;font-size:.86rem}.quote{border-left:3px solid #6ea8fe;padding:.65rem .8rem;background:#0c1527;border-radius:0 8px 8px 0;color:#dce8ff;font-family:ui-monospace,monospace;white-space:pre-wrap;overflow-wrap:anywhere}
div[data-testid="stMetric"]{background:#111b2e;border:1px solid #263653;border-radius:12px;padding:.8rem 1rem}.stButton button[kind="primary"]{background:#3978d4;border:0}
</style>""",
    unsafe_allow_html=True,
)
st.markdown(
    """<div class="hero"><div class="eyebrow">EVIDENCE-FIRST DOCUMENT QA</div><h1>DocSentinel</h1><p>Upload a PDF, ask a question, and compare Baseline RAG against DocSentinel's L1+L2 verified RAG.</p></div>""",
    unsafe_allow_html=True,
)

tab_live, tab_l1 = st.tabs(["1 · Live PDF QA (Baseline vs. Verified)", "2 · Deterministic L1 JSON Verifier"])

with tab_live:
    with st.sidebar:
        st.markdown("### Model Configuration")
        api_key_input = st.text_input(
            "OpenAI API Key (or set OPENAI_API_KEY env var)",
            type="password",
            value=os.getenv("OPENAI_API_KEY", ""),
        )
        model_name = st.text_input("Model", value=os.getenv("DOCSENTINEL_MODEL", "gpt-4o-mini"))
        l2_enabled = st.checkbox("Enable L2 Semantic Entailment", value=True)

    pdf_file = st.file_uploader("Upload a PDF document", type=["pdf"])
    question = st.text_input("Ask a question about the document", placeholder="e.g., When does the agreement terminate?")
    ask_clicked = st.button("Run Baseline vs. Verified QA", type="primary", disabled=not (pdf_file and question.strip()))

    if ask_clicked and pdf_file and question.strip():
        with st.spinner("Ingesting PDF and running retrieval + verification..."):
            chunks = [c.to_dict() for c in ingest_pdf_bytes(pdf_file.getvalue(), filename=pdf_file.name)]
            if not chunks:
                st.error("No extractable text found in the uploaded PDF.")
            else:
                settings = Settings(openai_api_key=api_key_input or None, llm_model=model_name, l2_enabled=l2_enabled)
                gen = LLMGenerator(api_key=settings.openai_api_key, model=settings.llm_model, base_url=settings.openai_base_url)
                if not gen.is_configured:
                    st.warning("No API key provided. Set OPENAI_API_KEY in your environment or sidebar to run live LLM generation.")
                else:
                    col_b, col_v = st.columns(2, gap="large")
                    b_res = run_baseline_qa(question, chunks, gen, top_k=settings.top_k_retrieval)
                    v_res = run_verified_qa(question, chunks, gen, settings=settings, top_k=settings.top_k_retrieval)

                    with col_b:
                        st.markdown("#### Baseline RAG (Unverified)")
                        if b_res.get("error"):
                            st.error(b_res["error"])
                        else:
                            st.write(b_res["answer"])
                        st.caption(f"Latency: {b_res['metrics']['latency_ms']} ms | Tokens: {b_res['metrics']['total_tokens']}")

                    with col_v:
                        st.markdown("#### DocSentinel Verified RAG")
                        if v_res["abstained"]:
                            st.error(f"ABSTAINED — {v_res.get('abstain_reason', 'Insufficient verified evidence.')}")
                        else:
                            st.success(f"RETURNED {v_res['supported_claim_count']} VERIFIED CLAIM(S)")
                            for c in v_res.get("supported_claims", []):
                                st.markdown(f"- **{c['claim']}** *(cited `{c['cited_chunk_id']}`)*")
                        st.caption(f"Latency: {v_res['metrics']['latency_ms']} ms | Tokens: {v_res['metrics']['total_tokens']}")

                    st.markdown("---")
                    st.markdown("#### Claim-Level Audit")
                    chunk_map = {c["chunk_id"]: c for c in chunks}
                    for idx, c in enumerate(v_res.get("claims", []), start=1):
                        badge = "good" if c.get("verified") else "bad"
                        with st.expander(f"Claim {idx} · L1: {c['verdict']} · L2: {c.get('l2_verdict', 'SKIPPED')}", expanded=True):
                            st.markdown(f"**Claim:** {c.get('claim', '')}")
                            st.markdown(f'<span class="tag {badge}">L1: {html.escape(c["verdict"])} | L2: {html.escape(str(c.get("l2_verdict", "SKIPPED")))}</span>', unsafe_allow_html=True)
                            cid = c.get("cited_chunk_id")
                            meta = chunk_map.get(cid, {})
                            st.markdown(f"**Source:** `{cid}` (doc: `{meta.get('doc_id', '?')}`, page: `{meta.get('page', '?')}`)")
                            if c.get("quote"):
                                st.markdown(f'<div class="quote">{html.escape(str(c["quote"]))}</div>', unsafe_allow_html=True)

with tab_l1:
    SAMPLES = {
        "Mixed evidence · recommended demo": run_demo(),
        "Clean citations · should pass L1": {
            "question": "When does the agreement terminate?",
            "chunks": [
                {"chunk_id": "contract::p4::c1", "text": "The agreement shall terminate on 31 December 2027 unless renewed in writing."},
                {"chunk_id": "contract::p7::c2", "text": "Any renewal must be agreed by both parties in a signed written instrument."},
            ],
            "claims": [
                {"text": "The agreement terminates on 31 December 2027.", "chunk_id": "contract::p4::c1", "quote": "The agreement shall terminate on 31 December 2027"},
                {"text": "Renewal requires a signed written agreement.", "chunk_id": "contract::p7::c2", "quote": "Any renewal must be agreed by both parties in a signed written instrument."},
            ],
        },
    }
    if "payload_editor" not in st.session_state:
        st.session_state.payload_editor = json.dumps(SAMPLES["Mixed evidence · recommended demo"], indent=2)

    selected = st.selectbox("Example scenario", list(SAMPLES.keys()))
    if st.button("Load example"):
        st.session_state.payload_editor = json.dumps(SAMPLES[selected], indent=2)
    payload_text = st.text_area("JSON payload", key="payload_editor", height=300)
    if st.button("Run L1 verification"):
        try:
            report = verify_payload(json.loads(payload_text))
            st.json(report)
        except Exception as exc:
            st.error(f"Invalid payload: {exc}")
