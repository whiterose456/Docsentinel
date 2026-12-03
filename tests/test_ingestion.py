import pymupdf
from docsentinel.ingestion import chunk_text, ingest_pdf_bytes


def test_chunk_text_preserves_offsets_and_ids():
    text = "A" * 100 + "B" * 100
    chunks = chunk_text(text, doc_id="sample", page=2, chunk_size=120, chunk_overlap=20)
    assert len(chunks) == 2
    assert chunks[0].chunk_id == "sample::p2::c1"
    assert chunks[0].page == 2
    assert chunks[0].char_start == 0
    assert chunks[0].char_end == 120
    assert chunks[1].chunk_id == "sample::p2::c2"
    assert chunks[1].char_start == 100


def test_ingest_pdf_bytes_extracts_pages():
    doc = pymupdf.open()
    page1 = doc.new_page()
    page1.insert_text((72, 72), "The agreement terminates on 31 December 2027.")
    page2 = doc.new_page()
    page2.insert_text((72, 72), "Renewal requires written consent from both parties.")
    pdf_bytes = doc.tobytes()
    doc.close()

    chunks = ingest_pdf_bytes(pdf_bytes, filename="Contract 2026.pdf", chunk_size=500, chunk_overlap=50)
    assert len(chunks) == 2
    assert chunks[0].doc_id == "contract_2026"
    assert chunks[0].page == 1
    assert "31 December 2027" in chunks[0].text
    assert chunks[1].page == 2
    assert "written consent" in chunks[1].text
