"""Harder independent evaluation. All documents and identities are synthetic."""

import asyncio
import json
import os
import re
import time
from pathlib import Path
from statistics import mean

from tools.live import demo

ROOT = Path(__file__).parent
TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".md": "text/markdown",
    ".txt": "text/plain",
}


def load_corpus(client):
    files = sorted(
        p
        for p in (ROOT / "challenge_data").iterdir()
        if p.suffix in TYPES and not p.name.startswith("~$")
    )
    for path in files:
        client.post(
            "/api/upload",
            params={"name": path.name},
            content=path.read_bytes(),
            headers={"Content-Type": TYPES[path.suffix]},
        ).raise_for_status()
    for _ in range(120):
        docs = client.get("/api/docs").raise_for_status().json()
        if any(d["status"] == "failed" for d in docs):
            raise RuntimeError("Indexing failed")
        if len(docs) == len(files) and all(d["status"] == "ready" for d in docs):
            return docs
        time.sleep(0.5)
    raise TimeoutError("Indexing timeout")


def contains(text, fact):
    return bool(re.search(r"(?<![\w.])" + re.escape(fact) + r"(?!\w)", text, re.I))


async def evaluate():
    os.environ["RAGAS_DO_NOT_TRACK"] = "true"
    os.environ["HF_HUB_OFFLINE"] = "1"
    from ragas.dataset_schema import SingleTurnSample
    from ragas.metrics import IDBasedContextRecall, RougeScore

    recall, rouge = IDBasedContextRecall(), RougeScore()
    cases = json.loads((ROOT / "challenge.json").read_text())
    rows = []
    negatives = []
    with demo(sample=False) as client:
        docs = load_corpus(client)

        def ask(q):
            return client.post("/api/ask", json={"question": q}).raise_for_status().json()

        for q, name, part, fact, ref in cases["labeled"]:
            a = ask(q)
            ids = [f"{x['file']}#{x['part']}" for x in a["citations"]]
            expected = f"{name}#{part}"
            response = re.sub(r"\s*\[\d+\]", "", a["answer"])
            sample = SingleTurnSample(
                user_input=q,
                reference_context_ids=[expected],
                retrieved_context_ids=ids,
                reference=ref,
                response=response,
            )
            rows.append(
                dict(
                    question=q,
                    answer=a["answer"],
                    mode=a["mode"],
                    expected=expected,
                    citations=ids,
                    fact_present=contains(response, fact),
                    id_recall=await recall.single_turn_ascore(sample) if ids else 0,
                    rouge_l=await rouge.single_turn_ascore(sample),
                )
            )
        for q in cases["unanswerable"]:
            r = ask(q)
            negatives.append(
                dict(
                    question=q,
                    answer=r["answer"],
                    declined=r["status"] == "insufficient_evidence" and not r["citations"],
                )
            )
    batches = []
    with demo(sample=False) as client:
        load_corpus(client)
        for case in cases["batches"]:
            reply = (
                client.post("/api/ask", json={"question": case["input"]}, timeout=300)
                .raise_for_status()
                .json()
            )
            ids = [f"{x['file']}#{x['part']}" for x in reply["citations"]]
            checks = []
            for section, expected in zip(reply["sections"], case["expected"]):
                actual = [ids[r - 1] for r in section["references"]]
                if expected:
                    passed = actual == [expected[0]] and contains(section["answer"], expected[1])
                else:
                    passed = not actual and section["status"] == "insufficient_evidence"
                checks.append(
                    dict(
                        question=section["question"],
                        answer=section["answer"],
                        citations=actual,
                        expected=expected,
                        passed=passed,
                    )
                )
            ok = len(checks) == len(reply["sections"]) == len(case["expected"]) and all(
                c["passed"] for c in checks
            )
            batches.append(dict(input=case["input"], passed=ok, checks=checks))
        probes = []
        for question, target, phrase, avoid in cases["paraphrases"]:
            reply = client.post("/api/ask", json={"question": question}).raise_for_status().json()
            ids = [f"{c['file']}#{c['part']}" for c in reply["citations"]]
            response = reply["answer"]
            conflicts = [value for value in avoid if contains(response, value)]
            if target:
                ok = ids == [target] and contains(response, phrase) and not conflicts
            else:
                ok = reply["status"] == "insufficient_evidence" and not ids
            probes.append(
                dict(
                    question=question,
                    expected=target,
                    phrase=phrase,
                    answer=response,
                    mode=reply["mode"],
                    citations=ids,
                    conflicts=conflicts,
                    passed=ok,
                )
            )
    summary = dict(
        probe_passes=sum(row["passed"] for row in probes),
        probes=len(probes),
        documents=len(docs),
        passages=sum(d["parts"] for d in docs),
        labeled=len(rows),
        first_correct=sum(r["citations"][:1] == [r["expected"]] for r in rows),
        recall=mean(r["id_recall"] for r in rows),
        rouge_l=mean(r["rouge_l"] for r in rows),
        expected_phrase=sum(r["fact_present"] for r in rows),
        joint_pass=sum(r["fact_present"] and r["expected"] in r["citations"] for r in rows),
        exact_citations=sum(r["citations"] == [r["expected"]] for r in rows),
        batch_passes=sum(b["passed"] for b in batches),
        batches=len(batches),
        declined=sum(n["declined"] for n in negatives),
        unsupported=len(negatives),
    )
    print(
        json.dumps(
            dict(
                summary=summary,
                results=rows,
                negative_results=negatives,
                batch_results=batches,
                probe_results=probes,
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(evaluate())
