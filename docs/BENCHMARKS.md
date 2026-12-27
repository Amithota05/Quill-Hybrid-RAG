# Retrieval and answer quality

## Original retrieval comparison

The [recorded benchmark](benchmark-results.json) uses four synthetic documents, eight passages, ten labeled questions and three unsupported questions. The [benchmark script](../tools/benchmark.py) warms each method, changes execution order with a fixed seed, and runs each question three times. Retrieval latency includes the database query and ranking work. Rank metrics use the first pass. MRR is the mean reciprocal rank of the labeled passage, assigning zero if absent.

| Retrieval method | First result correct | Top three | MRR | Median | p95 |
|---|---:|---:|---:|---:|---:|
| BM25 | 9/10 | 9/10 | 0.90 | 8.88 ms | 10.56 ms |
| Dense | 10/10 | 10/10 | 1.00 | 11.51 ms | 13.41 ms |
| Hybrid fusion | 10/10 | 10/10 | 1.00 | 11.79 ms | 15.34 ms |
| Hybrid plus cross-encoder | 10/10 | 10/10 | 1.00 | 51.99 ms | 60.06 ms |

One question separates BM25 from dense retrieval here. Reranking added 40.20 ms at the median with no change in top-one results. A larger unseen corpus with similar passages is needed to decide when the extra pass is worthwhile.

After an API warm-up, the client ran the ten questions twice sequentially using Ollama. The median was 1,053.38 ms and p95 was 1,484.70 ms. All 20 responses included the expected citation and the separate three unsupported questions were declined. Citation presence does not establish answer correctness. These timings describe one machine and model run. No concurrency or throughput claim follows.

## Seven-question demo

A local Windows Docker Compose run with Qwen2.5 1.5B used eight indexed files. One message produced six Ollama answers and an insufficient-evidence section in 6,555 ms of reported workflow time. The response reported 600 input and 137 output tokens in aggregate, including estimates for the refusal.

| Requested fact | Observed result | Evidence |
|---|---|---|
| Atlas production snapshot retention | 35 days | Continuity.pdf, page 1 |
| Follow-up asking how often they are taken | Every 4 hours | Same passage, memory used |
| Northwind deployment key owner | Release Engineering | Access handbook.docx, table 1 row 3 |
| Atlas PAY-407 | Ledger | Continuity.pdf, page 3 |
| Boreal PAY-407 | Disputes | Boreal.md, passage 4 |
| Orion checkout freeze | Friday at 18:30 UTC | Deployments.txt, passage 3 |
| Atlas PAY-999 | Declined | No references |

The overall status was partial. The first two answers reused one citation, leaving five distinct passages. One observed batch cannot supply percentiles. Its workflow time excludes final persistence and network overhead.

## Mixed-format development set

The [challenge](../tools/challenge.json) adds 43 requests over 39 passages. The [offline report](challenge-development.json) used real model inference with in-memory storage and NumPy cosine similarity. On 24 labeled questions, final-citation ID recall was 1.000 and mean ROUGE-L F1 was 0.837. All 24 had the expected phrase and exact citation set. Six unsupported queries were declined and three batches passed. The ten diagnostic probes improved from four to ten passes during development. These queries were used to refine the rules. Treat them as development regressions. A generalization estimate requires new examples.

## Reproduce on the current checkout

Start Quill in the desired mode. In PowerShell at the repository root, run the commands below. The files are saved outside the checkout. The ten-question benchmark uses the original questions with the current code, so new measurements may differ from the historical run.

```powershell
cmd /c 'docker compose exec -T api python - < tools\benchmark.py > "%USERPROFILE%\quill-benchmark.json"'
docker compose --profile eval run --rm --build -T evaluate python -m tools.challenge | Set-Content -Encoding utf8 "$HOME\quill-challenge.json"
(Get-Content "$HOME\quill-challenge.json" -Raw | ConvertFrom-Json).summary
```

Record the commit, hardware, model, mode, warm-up, corpus, sample size and any fallbacks with new results. Compare the same workload and measurement boundary across runs.
