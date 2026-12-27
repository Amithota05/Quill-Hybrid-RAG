"""Live checks and evaluation share a disposable, isolated workspace."""

import json
import os
import secrets
import time
from contextlib import contextmanager

import httpx


@contextmanager
def demo(*, sample=True):
    origin = os.environ.get("ORIGIN", "http://localhost:8080")
    with httpx.Client(
        base_url=os.getenv("QUILL_URL", "http://127.0.0.1:8080"),
        timeout=100,
        headers={"Origin": origin, "X-Quill": "1"},
        trust_env=False,
    ) as c:
        assert c.get("/health").raise_for_status().json()["status"] == "ok"
        password = secrets.token_urlsafe(24)
        profile = (
            c.post(
                "/api/register",
                json={"handle": "check_" + secrets.token_hex(6), "password": password},
            )
            .raise_for_status()
            .json()
        )
        c.headers["X-CSRF"] = profile["csrf"]
        try:
            if not sample:
                yield c
                return
            c.post("/api/sample", json={}).raise_for_status()
            for _ in range(120):
                docs = c.get("/api/docs").raise_for_status().json()
                if any(d["status"] == "failed" for d in docs):
                    raise RuntimeError("Indexing failed")
                if len(docs) == 4 and all(d["status"] == "ready" for d in docs):
                    break
                time.sleep(0.5)
            else:
                raise TimeoutError("Worker did not index sample documents in 60 seconds")
            yield c
        finally:
            c.post("/api/account/delete", json={"password": password}).raise_for_status()


if __name__ == "__main__":
    with demo() as c:
        r = c.post(
            "/api/stream", json={"question": "How long are backups retained?"}
        ).raise_for_status()
        assert r.headers["content-type"].startswith("text/event-stream")
        assert "event: delta" in r.text and "event: result" in r.text, r.text
        answer = json.loads(r.text.split("event: result\ndata: ")[1])
        assert (
            "30 days" in answer["answer"] and answer["citations"][0]["file"] == "Backup policy.md"
        ), answer
        assert len(c.get("/api/threads/" + answer["thread"]).raise_for_status().json()) == 1
        if os.getenv("GENERATOR") == "ollama":
            assert answer["mode"] == "ollama", (
                "Generation fell back to extractive mode. Check Ollama."
            )
        print(
            "PASS | API, sessions, database, Redis, worker, retrieval, SSE, citations and memory"
        )
