import io
import json
import re
import zipfile

import pytest
from fastapi import HTTPException
from pypdf import PdfWriter

from app.questions import decompose
from app.uploads import extract, upload_document
from tools.challenge import ROOT, load_corpus
from tools.live import demo


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1. A? 2. B? 3. C?", ["A?", "B?", "C?"]),
        ("• A\r\n- B\n* C", ["A", "B", "C"]),
        ("A; B? C?", ["A", "B?", "C?"]),
        (
            "How long are backups kept and how often are they taken?",
            ["How long are backups kept", "how often are they taken?"],
        ),
        ("Compare RTO and RPO", ["Compare RTO and RPO"]),
        ("What is the threshold of 1.5 percent?", ["What is the threshold of 1.5 percent?"]),
        ("Why? Why?", ["Why?", "Why?"]),
    ],
)
def test_question_forms(raw, expected):
    assert decompose(raw) == expected


@pytest.mark.parametrize("raw", ["?", "x" * 481, "Who? " * 9])
def test_bounds(raw):
    with pytest.raises(ValueError):
        decompose(raw)


@pytest.mark.parametrize("encrypted", [True, False])
def test_unreadable_pdf(encrypted):
    doc = PdfWriter()
    doc.add_blank_page(100, 100)
    if encrypted:
        doc.encrypt("password")
    buffer = io.BytesIO()
    doc.write(buffer)
    with pytest.raises(HTTPException) as error:
        extract("pdf", buffer.getvalue())
    assert error.value.status_code == 422
    if not encrypted:
        assert "OCR" in error.value.detail


@pytest.mark.parametrize(
    "extra", ["../file.xml", "word/vbaProject.bin", "word/embeddings/file", "dtd"]
)
def test_docx_limits(extra):
    buf = io.BytesIO()
    with (
        zipfile.ZipFile(ROOT / "challenge_data" / "Access handbook.docx") as src,
        zipfile.ZipFile(buf, "w") as doc,
    ):
        for name in src.namelist():
            data = src.read(name)
            if extra == "dtd" and name == "word/document.xml":
                data = data.replace(b"<w:document ", b"<!DOCTYPE document><w:document ")
            doc.writestr(name, data)
        if extra != "dtd":
            doc.writestr(extra, b"fixture")
    with pytest.raises(HTTPException) as error:
        extract("docx", buf.getvalue())
    assert error.value.status_code == 422


@pytest.mark.parametrize(
    ("name", "data", "mime", "code"),
    [
        ("file.pdf", b"test", "text/plain", 415),
        ("file.docx", b"test", "application/pdf", 415),
        ("file.pdf", b"x" * 5242881, "application/pdf", 413),
        ("../foo.pdf", b"test", "application/pdf", 422),
        ("file.pdf", b"not a pdf", "application/pdf", 422),
    ],
)
def test_invalid_upload(name, data, mime, code):
    with pytest.raises(HTTPException) as error:
        upload_document(None, name, data, mime)
    assert error.value.status_code == code


def test_original_multi_question_stream():
    request = (
        "1. How long are backups retained? 2. How frequently are backups taken? "
        "3. What is the rollback threshold? 4. What is the difference between RTO and RPO? "
        "5. Who is responsible for incident status updates? "
        "6. What is the company's annual leave policy? 7. Who won the FIFA World Cup?"
    )
    with demo() as client:
        response = client.post("/api/stream", json={"question": request}).raise_for_status()
        frames = [
            (name, json.loads(data))
            for name, data in re.findall(r"event: (\w+)\ndata: (.*)", response.text)
        ]
        event, result = frames[-1]
        sections = result["sections"]
        assert event == "result" and result["status"] == "partial"
        assert len(sections) == 7 and sections == [s for e, s in frames if e == "section"]
        assert [s["status"] for s in sections] == ["answered"] * 5 + ["insufficient_evidence"] * 2
        assert "30 days" in sections[0]["answer"] and "6 hours" in sections[1]["answer"]
        assert sections[0]["references"] == sections[1]["references"] == [1]
        assert all(not s["references"] for s in sections[-2:])
        for part in sections:
            for idx in part["references"]:
                assert 1 <= idx <= len(result["citations"]) and f"[{idx}]" in part["answer"]
        for key in ("input", "output"):
            assert result["usage"][key] == sum(p["usage"][key] for p in sections)
        history = client.get("/api/threads/" + result["thread"]).json()
        assert history == [{"question": request, "result": result}]
        assert client.post("/api/stream", json={"question": "Who? " * 9}).status_code == 422
        follow = (
            client.post(
                "/api/ask",
                json={"question": "How long are backups retained and how often are they taken?"},
            )
            .raise_for_status()
            .json()
        )
        assert (
            follow["sections"][1]["memory_used"] and "6 hours" in follow["sections"][1]["answer"]
        )
        followup = (
            client.post(
                "/api/ask",
                json={"thread": follow["thread"], "question": "How long are they retained?"},
            )
            .raise_for_status()
            .json()
        )
        assert followup["memory_used"] and "30 days" in followup["answer"]


def test_file_locations_and_removal():
    with demo(sample=False) as client:
        docs = load_corpus(client)
        assert len(docs) == 4 and sum(d["parts"] for d in docs) == 39
        answer = (
            client.post(
                "/api/ask",
                json={
                    "question": "How long are Atlas production snapshots retained?\nWho owns Northwind deployment keys?\nWhich team handles PAY-999 for Atlas?"
                },
            )
            .raise_for_status()
            .json()
        )
        first, second, missing = answer["sections"]
        refs = answer["citations"]
        assert "35 days" in first["answer"]
        assert refs[first["references"][0] - 1]["location"] == "Page 1"
        assert refs[second["references"][0] - 1]["location"] == "Table 1, row 3"
        assert missing["status"] == "insufficient_evidence" and not missing["references"]
        client.delete("/api/docs/" + refs[0]["document_id"]).raise_for_status()
        assert client.get("/api/threads/" + answer["thread"]).status_code == 404


@pytest.mark.parametrize(
    ("question", "passage", "accepted"),
    [
        ("Who handles OPS-341?", "The network team handles OPS-314.", False),
        ("What is the shipping fee?", "Shipping takes 4 days.", False),
        ("What is the shipping fee?", "Shipping is free.", True),
        ("How many technicians are on call?", "The technicians rotate every 4 weeks.", False),
        ("How many technicians are on call?", "Two technicians are assigned.", True),
        ("Who grants an exemption?", "The director signs every purchase.", False),
    ],
)
def test_specific_evidence(question, passage, accepted):
    from app.grounding import scoped_evidence

    assert bool(scoped_evidence(question, [{"quote": passage}])) is accepted


def test_batch_charges_each_question(monkeypatch):
    from app import main

    costs = []
    monkeypatch.setattr(main, "limit", lambda key, maximum, cost: costs.append(cost))
    main.begin("demo", main.Question(question="A? B? C?"))
    assert costs == [3]


def test_challenge_pdf_has_valid_cross_references():
    """Line ending conversion shifts PDF offsets even when recovery mode works."""
    from pypdf import PdfReader

    reader = PdfReader(ROOT / "challenge_data" / "Continuity.pdf", strict=True)
    assert len(reader.pages) == 3
    assert "PAY-407" in reader.pages[2].extract_text()
