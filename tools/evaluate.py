"""Offline retrieval ID recall and answer ROUGE-L against a fixed local fixture."""

import os

os.environ["RAGAS_DO_NOT_TRACK"] = "true"
os.environ["HF_HUB_OFFLINE"] = "1"
import asyncio
import json
import re
from pathlib import Path
from statistics import mean

from ragas.dataset_schema import SingleTurnSample
from ragas.metrics import IDBasedContextRecall, RougeScore

from tools.live import demo


async def main():
    recall = IDBasedContextRecall()
    rouge = RougeScore()
    results = []
    with demo() as c:
        for question, file, part, reference in json.loads(
            Path(__file__).with_name("cases.json").read_text()
        ):
            answer = c.post("/api/ask", json={"question": question}).raise_for_status().json()
            ids = [f"{h['file']}#{h['part']}" for h in answer["citations"]]
            sample = SingleTurnSample(
                user_input=question,
                reference_context_ids=[f"{file}#{part}"],
                retrieved_context_ids=ids,
                response=re.sub(r"\s*\[\d+\]", "", answer["answer"]),
                reference=reference,
            )
            results.append(
                dict(
                    question=question,
                    mode=answer["mode"],
                    citations=ids,
                    answer=answer["answer"],
                    id_recall=await recall.single_turn_ascore(sample),
                    rouge_l=await rouge.single_turn_ascore(sample),
                )
            )
        checks = []
        for q in [
            "What is our vacation policy?",
            "What is the capital of France?",
            "Who won the FIFA World Cup?",
        ]:
            checks.append(
                c.post("/api/ask", json={"question": q}).raise_for_status().json()["status"]
                == "insufficient_evidence"
            )
    print(
        json.dumps(
            {
                "id_recall": mean(r["id_recall"] for r in results),
                "rouge_l": mean(r["rouge_l"] for r in results),
                "unanswerable_passes": sum(checks),
                "unanswerable_cases": len(checks),
                "results": results,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
