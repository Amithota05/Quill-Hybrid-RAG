"""A correct passage ID alone does not establish the meaning of its numbers."""

from unittest.mock import Mock

import pytest

from app import engine
from app.sources import SAMPLES


def state(question, quote=None, previous=""):
    passage = quote or SAMPLES["Backup policy.md"].split("\n\n")[0]
    return {
        "question": question,
        "query": question
        + (f" Topic: Backup policy.md. Previous question: {previous}" if previous else ""),
        "memory_used": bool(previous),
        "hits": [{"quote": passage, "rerank": 5, "cosine": 0.85, "bm25": 3}],
    }


@pytest.mark.parametrize(
    "wrong",
    [
        "Production database backups are retained for 6 hours. [1]",
        "Backups are retained for 30 hours. [1]",
        "Backups are retained for 30 days or 6 hours. [1]",
        "Backups run every 30 days. [1]",
        "Backups are retained for 130 days. [1]",
    ],
)
def test_generated_retention_must_match_fact(monkeypatch, wrong):
    monkeypatch.setenv("GENERATOR", "ollama")
    gen = Mock(
        return_value={"answer": wrong, "mode": "ollama", "usage": {"input": 61, "output": 11}}
    )
    monkeypatch.setattr(engine, "generate", gen)
    request = state("How long are backups retained?")
    result = engine.compose(request)["result"]
    assert result["answer"] == "Encrypted backups are retained for 30 days. [1]"
    assert result["mode"] == "extractive"
    assert result["usage"] == {"input": 61, "output": 11}
    assert "6 hours" not in gen.call_args.args[1][0]["quote"]
    assert "6 hours" in result["citations"][0]["quote"]


def test_current_question_selects_frequency(monkeypatch):
    monkeypatch.setenv("GENERATOR", "ollama")
    gen = Mock(return_value={"answer": "They are retained for 30 days. [1]", "mode": "ollama"})
    monkeypatch.setattr(engine, "generate", gen)
    request = state("How often are they taken?", previous="How long are backups retained?")
    result = engine.compose(request)["result"]
    assert "30 days" not in result["answer"]
    assert "6 hours" in result["answer"]
    assert "retained" not in gen.call_args.args[0]
    assert "30 days" not in gen.call_args.args[1][0]["quote"]


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("What is the retention period for logs?", "14 weeks"),
        ("How frequently are logs copied?", "12 minutes"),
    ],
)
def test_no_dependency_on_sample_values_or_order(monkeypatch, question, expected):
    monkeypatch.setenv("GENERATOR", "extractive")
    request = state(question, "Logs are kept for 14 weeks. Logs are copied every 12 minutes.")
    result = engine.compose(request)["result"]
    assert expected in result["answer"]
    assert not ("14 weeks" in result["answer"] and "12 minutes" in result["answer"])


def test_supported_paraphrase_preserves_mode_and_source(monkeypatch):
    monkeypatch.setenv("GENERATOR", "ollama")
    request = state("How long are backups retained?")
    gen = Mock(return_value={"answer": "Backup retention is 30 days. [1]", "mode": "ollama"})
    monkeypatch.setattr(engine, "generate", gen)
    result = engine.compose(request)["result"]
    assert result["mode"] == "ollama"
    assert result["citations"] == request["hits"]
