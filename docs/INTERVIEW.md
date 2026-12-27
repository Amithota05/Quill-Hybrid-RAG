# Interview guide

## A 60-second explanation

I built Quill for asking questions across a small private document collection. Imagine you are on call and need to know exactly when to roll back a release. A background worker splits runbooks, creates normalized 384-dimensional vectors and writes them to PostgreSQL. BM25 handles literal terms like SEV-1, and pgvector cosine search finds semantically related passages. Reciprocal rank fusion combines the lists. A cross-encoder then sees the question and each candidate together. The workflow can decline, extract a sentence or use a local Qwen model. Every answer exposes its source passage. I can show which document was used and reproduce my evaluation.

## Demonstrate the v2 changes

Use the [three-question demo](V2.md#three-minute-demo). Explain why the API charges for each subquestion, why the graph runs sequentially, and how two sections can share a citation. Show the distinction between the location of a PDF passage and a table row in a Word document.

The original failure mixed up backup frequency and retention. Both numbers were in the right passage, which meant perfect citation recall could still hide a wrong answer. Show how the harder probes check both the expected phrase and competing values. Explain that these examples were used to improve the system and describe how you would collect an unseen evaluation set.

## Demo in four minutes

1. Create a private account. Load the four synthetic runbooks. Show the queued to indexed transition.
2. Ask “How long are backups retained?” Expand citation 1 and Inspect JSON. Identify the 30-day passage and the score fields.
3. Ask “How often are they taken?” Point out memory_used and the six-hour interval. A new chat starts without a topic.
4. Ask “What is the rollback threshold?” Show the two percent error rate for three consecutive minutes. Explain why the five percent canary traffic share in the same passage answers a different question.
5. Ask “Who won the FIFA World Cup?” Look for insufficient_evidence and an empty citation list. Then ask “List my sources” to show the second tool.
6. Sign in to another account in a separate browser profile. It should see an empty library. Show the cross-owner database tests.
7. Show docs/evaluation.json, explain the metric limits and discuss the difference between the two answer modes.

## Follow-up questions

**Why combine two searches?** A product code or error identifier can be rare and highly informative to BM25. A paraphrase may have little word overlap and still have a high embedding similarity. Both models can fail. The next evaluation should compare lexical, dense, fusion and reranked results independently on held-out queries.

**How does fusion work?** For every candidate, sum 1 / (60 + rank) across lists where it appears. A document ranked second by both systems scores 2/62. One ranked first by only one system scores 1/61. This avoids directly adding BM25 scores to cosine similarities.

**Why run a second model?** The embedding model encodes each passage once. The cross-encoder attends jointly to query and passage tokens on each request. It is more expensive, so it runs only on the top ten fused candidates. Its raw logit is a ranking signal, never a calibrated probability.

**Is this an autonomous agent?** The graph uses deterministic planning and a fixed allowlist of two LangChain tools. The model cannot select an arbitrary action. The planner rewrites selected follow-ups using the previous answered turn. The workflow branches to the catalog or evidence-based response. A persistence layer outside the graph records the turn.

**What happens if a worker dies?** A database function claims one row with a lease using FOR UPDATE SKIP LOCKED. Model computation runs outside the transaction. When the worker returns it checks its attempt number while holding the document row lock. A stale worker cannot overwrite newer work. Chunks and ready status commit together. Leases expire after five minutes. Repeated failures mark the job failed.

**Why no vector index?** This version computes exact cosine distance for at most 32 files of up to 160 chunks each per workspace. It also recomputes BM25 in Python. For larger corpora, move lexical retrieval into an indexed BM25 engine, use pgvector HNSW with a tenant-aware candidate strategy, pool connections, and measure recall against exact search. The present implementation makes no high-throughput claim.

**Where does streaming start?** SSE delivers graph stages during execution. Answer deltas come after the answer is constructed, citations are validated and the turn commits. This supports structured output and prevents a hallucinated reference from reaching the browser prematurely. It adds time to the first displayed word.

**What do the metrics say?** ID-based context recall checks whether the expected chunk appears among final citations. ROUGE-L measures word sequence overlap against reference answers. Neither proves semantic correctness or faithfulness. Ten questions and three abstention checks constitute a regression set. A production evaluation would need unseen documents, human relevance labels, adversarial cases, precision, latency distributions and a groundedness review.

**Where can it fail?** Short ambiguous questions can select the wrong topic. A real passage may be irrelevant. A malicious file may influence a generated answer. A valid reference index proves the passage exists, without proving entailment. English MiniLM models can truncate very dense text. Use the displayed passages for verification.

## Resume wording after you run it

- Built a FastAPI knowledge assistant combining BM25, pgvector cosine search, reciprocal rank fusion and MiniLM cross-encoder reranking with passage-level citations.
- Implemented a LangGraph workflow with two read-only tools, PostgreSQL conversation history, Redis-backed sessions and SSE responses. Added optional local Qwen generation and Langfuse telemetry.
- Evaluated cited-passage recall and answer overlap with RAGAS on a reproducible 10-question synthetic set. Tested workspace isolation, MFA, upload validation and recovery from ingestion failures.

Only quote figures you have reproduced. State the dataset size, answer mode and hardware for any performance claim. Do not describe ROUGE-L as accuracy.
