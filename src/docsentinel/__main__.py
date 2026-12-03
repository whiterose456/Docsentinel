"""Command-line interface for Docsentinel."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import Settings
from .demo import run_demo
from .generator import LLMGenerator
from .ingestion import ingest_pdf_file
from .pipeline import run_baseline_qa, run_verified_qa
from .verifier import verify_payload


def main() -> int:
    parser = argparse.ArgumentParser(prog="docsentinel", description="Evidence-first citation verifier")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("demo", help="run the built-in deterministic demonstration")
    verify_parser = subparsers.add_parser("verify", help="verify a structured answer JSON file")
    verify_parser.add_argument("--input", required=True, help="path to input JSON")
    ask_parser = subparsers.add_parser("ask", help="run end-to-end PDF QA and verification")
    ask_parser.add_argument("--pdf", required=True, help="path to source PDF file")
    ask_parser.add_argument("--question", required=True, help="question to answer")
    ask_parser.add_argument("--baseline", action="store_true", help="run unverified Baseline RAG instead of Verified RAG")
    args = parser.parse_args()

    try:
        if args.command == "demo":
            report = run_demo()
        elif args.command == "verify":
            with Path(args.input).open("r", encoding="utf-8") as handle:
                report = verify_payload(json.load(handle))
        else:
            settings = Settings.from_env()
            chunks = [
                c.to_dict()
                for c in ingest_pdf_file(
                    args.pdf,
                    chunk_size=settings.chunk_size,
                    chunk_overlap=settings.chunk_overlap,
                )
            ]
            generator = LLMGenerator(
                api_key=settings.openai_api_key,
                model=settings.llm_model,
                base_url=settings.openai_base_url,
            )
            if args.baseline:
                report = run_baseline_qa(args.question, chunks, generator, top_k=settings.top_k_retrieval)
            else:
                report = run_verified_qa(args.question, chunks, generator, settings=settings, top_k=settings.top_k_retrieval)
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"docsentinel: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
