import json
from types import SimpleNamespace

from docsentinel.generator import LLMGenerator
from docsentinel.pipeline import run_baseline_qa, run_verified_qa


class _FakeCompletions:
    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)

    def create(self, **kwargs):
        content = self._responses.pop(0)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
            usage=SimpleNamespace(prompt_tokens=50, completion_tokens=20, total_tokens=70),
        )


def _make_fake_client(responses: list[str]):
    return SimpleNamespace(chat=SimpleNamespace(completions=_FakeCompletions(responses)))


def test_verified_pipeline_accepts_supported_claim():
    chunks = [
        {
            "chunk_id": "doc::p1::c1",
            "doc_id": "doc",
            "page": 1,
            "text": "The agreement shall terminate on 31 December 2027 unless renewed in writing.",
        }
    ]
    llm_json = json.dumps(
        {
            "claims": [
                {
                    "text": "The agreement terminates on 31 December 2027.",
                    "chunk_id": "doc::p1::c1",
                    "quote": "The agreement shall terminate on 31 December 2027",
                }
            ],
            "abstain_reason": None,
        }
    )
    l2_json = json.dumps({"verdict": "SUPPORTED", "reason": "Exact match."})
    gen = LLMGenerator(api_key=None, client=_make_fake_client([llm_json, l2_json]))

    result = run_verified_qa("When does the agreement terminate?", chunks, gen)
    assert not result["abstained"]
    assert result["decision"] == "RETURN_VERIFIED"
    assert result["supported_claim_count"] == 1
    assert result["claims"][0]["l2_verdict"] == "SUPPORTED"


def test_verified_pipeline_abstains_on_short_quote():
    chunks = [
        {
            "chunk_id": "doc::p1::c1",
            "doc_id": "doc",
            "page": 1,
            "text": "The agreement shall terminate on 31 December 2027.",
        }
    ]
    llm_json = json.dumps(
        {
            "claims": [
                {
                    "text": "The agreement exists.",
                    "chunk_id": "doc::p1::c1",
                    "quote": "The agreement",
                }
            ],
            "abstain_reason": None,
        }
    )
    gen = LLMGenerator(api_key=None, client=_make_fake_client([llm_json]))
    result = run_verified_qa("Does the agreement exist?", chunks, gen)
    assert result["abstained"]
    assert result["claims"][0]["verdict"] == "QUOTE_TOO_SHORT"


def test_baseline_pipeline_returns_prose():
    chunks = [{"chunk_id": "doc::p1::c1", "doc_id": "doc", "page": 1, "text": "Termination is Dec 31, 2027."}]
    gen = LLMGenerator(api_key=None, client=_make_fake_client(["It terminates on Dec 31, 2027 [doc::p1::c1]."]))
    result = run_baseline_qa("When does it terminate?", chunks, gen)
    assert "Dec 31, 2027" in result["answer"]
    assert result["metrics"]["total_tokens"] == 70


def test_verified_pipeline_abstains_on_malformed_json():
    chunks = [{"chunk_id": "doc::p1::c1", "doc_id": "doc", "page": 1, "text": "Termination is Dec 31, 2027."}]
    gen = LLMGenerator(api_key=None, client=_make_fake_client(["not valid json {"]))
    result = run_verified_qa("When does it terminate?", chunks, gen)
    assert result["abstained"]
    assert result["decision"] == "ABSTAIN"
    assert "Malformed JSON" in result["abstain_reason"]


def test_verified_pipeline_abstains_on_api_error():
    class _FailingCompletions:
        def create(self, **kwargs):
            raise RuntimeError("Simulated API outage")

    failing_client = SimpleNamespace(chat=SimpleNamespace(completions=_FailingCompletions()))
    chunks = [{"chunk_id": "doc::p1::c1", "doc_id": "doc", "page": 1, "text": "Termination is Dec 31, 2027."}]
    gen = LLMGenerator(api_key=None, client=failing_client)
    result = run_verified_qa("When does it terminate?", chunks, gen)
    assert result["abstained"]
    assert "API error" in result["abstain_reason"]


def test_verified_pipeline_rejects_contradicted_and_insufficient_l2():
    chunks = [
        {
            "chunk_id": "doc::p1::c1",
            "doc_id": "doc",
            "page": 1,
            "text": "The subscription renews annually unless cancelled 30 days prior.",
        }
    ]
    llm_json = json.dumps(
        {
            "claims": [
                {
                    "text": "The subscription renews monthly.",
                    "chunk_id": "doc::p1::c1",
                    "quote": "The subscription renews annually unless cancelled 30 days prior.",
                },
                {
                    "text": "The penalty fee is $500.",
                    "chunk_id": "doc::p1::c1",
                    "quote": "The subscription renews annually unless cancelled 30 days prior.",
                },
            ],
            "abstain_reason": None,
        }
    )
    l2_contradicted = json.dumps({"verdict": "CONTRADICTED", "reason": "Annual vs monthly."})
    l2_insufficient = json.dumps({"verdict": "INSUFFICIENT", "reason": "No fee mentioned."})
    gen = LLMGenerator(api_key=None, client=_make_fake_client([llm_json, l2_contradicted, l2_insufficient]))
    result = run_verified_qa("What are the renewal and fee terms?", chunks, gen)
    assert result["abstained"]
    assert result["supported_claim_count"] == 0
    assert result["claims"][0]["l2_verdict"] == "CONTRADICTED"
    assert result["claims"][1]["l2_verdict"] == "INSUFFICIENT"


def test_verified_pipeline_partial_filtering_keeps_only_supported_claims():
    chunks = [
        {
            "chunk_id": "doc::p1::c1",
            "doc_id": "doc",
            "page": 1,
            "text": "The agreement shall terminate on 31 December 2027 unless renewed in writing.",
        }
    ]
    llm_json = json.dumps(
        {
            "claims": [
                {
                    "text": "The agreement terminates on 31 December 2027.",
                    "chunk_id": "doc::p1::c1",
                    "quote": "The agreement shall terminate on 31 December 2027",
                },
                {
                    "text": "There is an automatic 90-day extension.",
                    "chunk_id": "doc::p1::c1",
                    "quote": "The agreement automatically extends for 90 days",
                },
            ],
            "abstain_reason": None,
        }
    )
    l2_supported = json.dumps({"verdict": "SUPPORTED", "reason": "Matches termination date."})
    gen = LLMGenerator(api_key=None, client=_make_fake_client([llm_json, l2_supported]))
    result = run_verified_qa("What are the termination terms?", chunks, gen)
    assert not result["abstained"]
    assert result["decision"] == "RETURN_VERIFIED"
    assert result["claim_count"] == 2
    assert result["supported_claim_count"] == 1
    assert result["supported_claims"][0]["claim"] == "The agreement terminates on 31 December 2027."
