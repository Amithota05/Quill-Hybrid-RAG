"""Run via stdin in Quill's running API container. Uses a temporary sample account.
The ten labeled questions match tools/cases.json. No credentials are printed.
"""

import json
import math
import os
import random
import statistics
import sys
import time
import uuid
from collections import defaultdict

from app.db import db
from app.engine import plan
from app.neural import embed, rank
from app.retrieve import bm25, fuse
from tools.live import demo

CASES = [
    ["How long are backups retained?", "Backup policy.md", 1],
    ["How quickly must a SEV-1 page be acknowledged?", "Incident handbook.md", 1],
    ["What is the RTO?", "Backup policy.md", 2],
    ["When do contractor accounts expire?", "Access controls.md", 1],
    ["What is the rollback threshold?", "Release checklist.md", 1],
    ["How often do we rotate service account keys?", "Access controls.md", 2],
    ["How long after recovery is the postmortem due?", "Incident handbook.md", 2],
    [
        "How many reviewers are required for production changes?",
        "Release checklist.md",
        2,
    ],
    ["How frequently do we test restores?", "Backup policy.md", 1],
    [
        "How often must status updates be posted during an incident?",
        "Incident handbook.md",
        1,
    ],
]
NEGATIVE = [
    "What is our vacation policy?",
    "What is the capital of France?",
    "Who won the FIFA World Cup?",
]


def retrieve(owner, query, method):
    vector = None if method == "bm25" else str(embed([query])[0])
    with db(owner, True) as conn:
        rows = conn.execute(
            """
            SELECT doc::text, part, name, passage,
                   1-(embedding <=> %s::vector) AS similarity
            FROM chunks JOIN documents ON doc=id AND chunks.owner_id=documents.owner_id
            WHERE status='ready' ORDER BY similarity DESC,name,part,doc
        """,
            (vector,),
        ).fetchall()
    dense = list(range(min(16, len(rows))))
    if method == "dense":
        order = dense
    else:
        texts = [r["name"] + " " + r["passage"] for r in rows]
        scores = bm25(query, texts)
        lexical = sorted(
            [i for i, v in enumerate(scores) if v > 0],
            key=scores.__getitem__,
            reverse=True,
        )[:16]
        order = lexical if method == "bm25" else fuse(lexical, dense)[:10]
        if method == "reranked":
            logits = rank(query, [texts[i] for i in order])
            order = [
                i
                for i, v in sorted(
                    zip(order, logits, strict=True),
                    key=lambda pair: round(pair[1], 4),
                    reverse=True,
                )
            ]
    return [(rows[i]["name"], rows[i]["part"]) for i in order]


def summary(times):
    s = sorted(times)
    if not s:
        return {"n": 0}
    return {
        "n": len(s),
        "median_ms": round(statistics.median(s), 2),
        "p95_ms": round(s[math.ceil(0.95 * len(s)) - 1], 2),
    }


def benchmark(client):
    rng = random.Random(47)
    owner = client.get("/api/me").raise_for_status().json()["id"]
    methods = ["bm25", "dense", "hybrid", "reranked"]
    times = defaultdict(list)
    first_ranks = defaultdict(list)
    for m in methods:
        retrieve(owner, CASES[0][0], m)
    print("Comparing retrieval methods...", file=sys.stderr, flush=True)
    for repeat in range(3):
        for q, name, part in CASES:
            query = plan(dict(question=q, owner=owner, thread=str(uuid.uuid4())))[
                "query"
            ]
            for method in rng.sample(methods, len(methods)):
                start = time.perf_counter()
                hits = retrieve(owner, query, method)
                times[method].append((time.perf_counter() - start) * 1000)
                if repeat == 0:
                    first_ranks[method].append(
                        hits.index((name, part)) + 1 if (name, part) in hits else None
                    )
    comparison = {}
    for m in methods:
        ranks = first_ranks[m]
        comparison[m] = {
            **summary(times[m]),
            "top1_of_10": ranks.count(1),
            "top3_of_10": sum(bool(r and r <= 3) for r in ranks),
            "mrr": round(statistics.mean(1 / r if r else 0 for r in ranks), 4),
        }
    configured = os.getenv("GENERATOR", "extractive")

    def ask(q):
        start = time.perf_counter()
        result = client.post("/api/ask", json={"question": q}).raise_for_status().json()
        return result, round((time.perf_counter() - start) * 1000, 2)

    print("Warming API and model...", file=sys.stderr, flush=True)
    ask(CASES[0][0])
    records = []
    by_mode = defaultdict(list)
    for repeat in range(2):
        for q, name, part in rng.sample(CASES, len(CASES)):
            answer, ms = ask(q)
            mode = answer["mode"] if answer["status"] == "answered" else "abstained"
            if mode == "extractive" and configured == "ollama":
                mode = "extractive_fallback"
            by_mode[mode].append(ms)
            records.append(
                dict(
                    question=q,
                    mode=mode,
                    http_ms=ms,
                    workflow_ms=answer["latency_ms"],
                    expected_citation=any(
                        c["file"] == name and c["part"] == part
                        for c in answer["citations"]
                    ),
                )
            )
            print(f"{len(records)}/20 {mode} {ms} ms", file=sys.stderr, flush=True)
    refused = sum(ask(q)[0]["status"] == "insufficient_evidence" for q in NEGATIVE)
    return {
        "configured": configured,
        "dataset": "4 synthetic files, 10 labeled questions, 3 unsupported questions",
        "retrieval": comparison,
        "http_by_mode": {m: summary(t) for m, t in by_mode.items()},
        "expected_citations_of_20": sum(r["expected_citation"] for r in records),
        "unsupported_declined_of_3": refused,
        "requests": records,
    }


if __name__ == "__main__":
    with demo() as c:
        report = benchmark(c)
    print(json.dumps(report, indent=2))
