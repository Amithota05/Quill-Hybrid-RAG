import uuid
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from app import engine
from app.db import cache
from app.neural import embed, rank
from app.retrieve import bm25, fuse
from app.security import limit, secret
from app.sources import split, validate


@pytest.mark.parametrize(
    "file,data",
    [
        ("../folder.txt", b"hello"),
        ("notes.js", b"abc"),
        ("a.md.exe", b"hello"),
        ("a.txt", b"\xff"),
        ("text.txt", b"ab\x00c"),
        ("a.txt", b"x" * 65537),
        ("a.txt", b"  "),
        ("a.md", b"line\n\n" * 162),
        ("b\u202e.txt", b"x"),
    ],
)
def test_invalid(file, data):
    with pytest.raises(HTTPException):
        validate(file, data)


def test_chunk_boundaries():
    chunks = split("x" * 1300)
    assert all(len(p) <= 650 for p in chunks)
    assert chunks[0][-75:] == chunks[1][:75]
    assert split("one\n\ntwo") == ["one", "two"]


def test_keyword_and_fusion():
    first, second = bm25("sev-1", ["sev-1 sev-1", "other"])
    assert first > second == 0
    assert not bm25("test", [])
    assert fuse([7, 2, 4], [4, 2, 3]) == [4, 2, 7, 3]  # 1/61 + 1/63 exceeds 2/62


def test_models():
    v = embed(["a query"])[0]
    assert len(v) == 384 and sum(i * i for i in v) == pytest.approx(1)
    yes, no = rank("When are backups made?", ["Backups run daily.", "Flowers bloom in spring."])
    assert yes > no


def test_limit():
    key = "check" + uuid.uuid4().hex
    limit(key, 1)
    with pytest.raises(HTTPException) as err:
        limit(key, 1)
    assert err.value.status_code == 429 and cache.ttl("rate:" + key) > 0


def test_secret(monkeypatch):
    monkeypatch.setenv("UNSAFE", "a" * 64)
    with pytest.raises(RuntimeError):
        secret("UNSAFE")


@pytest.mark.parametrize("ref", [0, 2, -1])
def test_hallucinated_reference_rejected(monkeypatch, ref):
    client = MagicMock()
    monkeypatch.setattr(engine.httpx, "Client", client)
    client.return_value.__enter__.return_value.post.return_value.json.return_value = {
        "message": {"content": '{"answer":"test","references":[' + str(ref) + "]}"}
    }
    with pytest.raises(ValueError):
        engine.generate("test", [{"quote": "text"}])


def test_fallback(monkeypatch):
    monkeypatch.setenv("GENERATOR", "ollama")
    monkeypatch.setattr(engine, "generate", MagicMock(side_effect=TimeoutError))
    out = engine.compose(
        {
            "hits": [dict(rerank=5, cosine=0.5, quote="Verified text.")],
            "question": "text",
            "query": "text",
        }
    )["result"]
    assert out["mode"] == "extractive" and out["answer"] == "Verified text. [1]"


def test_telemetry_without_content(monkeypatch):
    fake = MagicMock()
    monkeypatch.setattr(engine, "tracer", lambda: fake)
    private = "Confidential 875421"
    list(engine.run(uuid.uuid4(), uuid.uuid4(), private))
    assert private not in str(fake.mock_calls)
    span = fake.start_observation.return_value
    assert span.update.call_args.kwargs["usage_details"]["input"] > 0
    assert "latency_ms" in span.update.call_args.kwargs["metadata"]
    span.end.assert_called_once()


def test_langfuse_sdk_exports_without_cloud(monkeypatch):
    import json

    from langfuse import Langfuse
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
    from opentelemetry.sdk.trace.sampling import ALWAYS_ON

    sink = InMemorySpanExporter()
    sdk = Langfuse(
        public_key="pk-lf-local-test",
        secret_key="sk-lf-local-test",
        tracer_provider=TracerProvider(sampler=ALWAYS_ON),
        span_exporter=sink,
    )
    monkeypatch.setattr(engine, "tracer", lambda: sdk)
    try:
        result = list(engine.run(uuid.uuid4(), uuid.uuid4(), "private-query-445"))[-1][1]
        sdk.flush()
        span = sink.get_finished_spans()[0]
        assert span.name == "quill.query"
        attrs = span.attributes
        assert "private-query-445" not in str(attrs)
        assert json.loads(attrs["langfuse.observation.usage_details"]) == result["usage"]
        assert attrs["langfuse.observation.metadata.latency_ms"] == result["latency_ms"]
    finally:
        sdk.shutdown()
