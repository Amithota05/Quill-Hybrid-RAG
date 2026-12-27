# Quill

[![Quill checks](https://github.com/Amithota05/Quill-Hybrid-RAG/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Amithota05/Quill-Hybrid-RAG/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-28557a)
![Docker Compose](https://img.shields.io/badge/Docker-Compose-1767ad)

**Ask several questions about private documents and check the passage behind each answer.** Quill combines keyword and vector search, reranks passages, and can answer from source text or a local language model. Each question can be answered or declined independently.

[Quick start](#quick-start) · [Architecture](#architecture) · [Evaluation](#evaluation) · [API](docs/API.md) · [Security](docs/SECURITY.md) · [Release notes](CHANGELOG.md)

![Quill answering a retention question from a PDF, identifying a team in a Word table and declining an unsupported error code](docs/quill-v2.png)

## Quick start

Use Docker Desktop with Linux containers or Docker Engine with Compose v2, on x86-64 with AVX2. Allow at least 4 GB of Docker memory for the default stack and more for Ollama. The first build needs internet access. Both retrieval models are included. The default mode needs no API key or host Python installation.

```sh
git clone https://github.com/Amithota05/Quill-Hybrid-RAG.git
cd Quill-Hybrid-RAG
```

**Windows PowerShell**

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1
```

**Linux or macOS** with OpenSSL and a compatible amd64 runtime

```sh
sh start.sh
```

Startup generates a private `.env` if missing, provisions the database, waits for healthy services and runs a smoke test. Open [localhost:8080](http://localhost:8080) and create an account. Keep the exact hostname for origin checks. The setup container exits after provisioning.

## Try it in two minutes

Choose **Load sample handbook**. Wait for the four documents to finish indexing, then paste this message.

```text
How long are backups retained?
How often are they taken?
Who won the FIFA World Cup?
```

The first two answers should distinguish **30 days** of retention from a backup **every 6 hours**. Both facts come from one passage. The handbook has no World Cup result, so Quill should decline that part and mark the turn as partial.

For a second demo, choose **Add files** and select all four files in [tools/challenge_data](tools/challenge_data). Ask the following together.

```text
Which team handles PAY-407 for Atlas?
Which team handles PAY-407 for Boreal?
Who owns Northwind deployment keys?
Which team handles PAY-999 for Atlas?
```

Look for Ledger in the PDF, Disputes in the Markdown file, Release Engineering in the Word table and no citation for PAY-999. Expand a citation to see the source text and ranking signals. **Inspect JSON** shows per-question references, usage, latency and memory use.

| Input | Limit per file | Citation location |
|---|---|---|
| Text PDF | 5 MiB, 80 pages | Page |
| DOCX | 5 MiB | Body paragraph or table row |
| UTF-8 TXT and Markdown | 64 KiB | Passage |

Each workspace supports 32 files with up to 160 passages each. Scanned documents need OCR before upload. Complex layouts may lose reading order. [Detailed limits](docs/V2.md#file-handling)

## Architecture

```mermaid
flowchart TD
  A["FastAPI"] --> B["Validate uploads and extract text"]
  B --> C["PostgreSQL job queue"]
  C --> D["Worker chunks and embeds text"]
  D --> E["Owner-scoped passages and pgvector"]
  A --> F["Split up to eight questions"]
  F --> G["LangGraph planner and turn history"]
  G --> H["List sources"]
  G --> I["Search sources"]
  E --> I
  I --> J["BM25"]
  I --> K["Cosine similarity"]
  J --> L["Reciprocal rank fusion"]
  K --> L
  L --> M["Cross-encoder and evidence checks"]
  M --> N["Extract, generate or decline"]
  H --> O["Combine sections and persist one turn"]
  N --> O
  O --> P["Final JSON or SSE result"]
```

- **Ingestion.** A separate worker leases queued jobs using PostgreSQL row locks and SKIP LOCKED. It embeds passages into 384-dimensional vectors and publishes them atomically. Expired leases allow retries.
- **Retrieval.** BM25 and cosine search each nominate up to 16 passages. Reciprocal rank fusion combines the lists. A MiniLM cross-encoder scores up to ten candidates. The evidence checks consider identifiers, requested facts and competing values.
- **Conversation.** A rule-based English parser separates questions. Sequential execution lets a follow-up refer to an earlier section. SSE emits provisional sections while processing. The server checks source IDs before committing the turn and returning the final result.
- **Isolation.** PostgreSQL row-level security scopes documents and history. Redis holds sessions and rate counters. Each subquestion consumes one unit of the query quota. The graph exposes only two read-only tools.

## Evaluation

Run the following against the default extractive stack. The first evaluator build can take several minutes.

```sh
docker compose --profile test run --rm --build tests
docker compose --profile eval run --rm --build evaluate
docker compose --profile eval run --rm --build evaluate python -m tools.challenge
```

| Evidence | Observation | Scope |
|---|---|---|
| [Retrieval comparison](docs/BENCHMARKS.md) | BM25 ranked the expected passage first for 9/10 questions. Dense, hybrid and reranked search each reached 10/10. | Original four-file corpus |
| [Local Ollama benchmark](docs/benchmark-results.json) | 1.05 s median, 1.48 s p95 across 20 warmed HTTP requests | Original single-question benchmark |
| [Mixed-format challenge](docs/challenge-development.json) | 24/24 expected passages and phrases, 6/6 unsupported questions declined, 3/3 batches passed | Extractive development replay with in-memory storage |
| [Seven-question demo](docs/BENCHMARKS.md#seven-question-demo) | Six cited Ollama answers, one refusal and five distinct passages in 6.555 s | One local Docker run |

The original comparison found **no additional top-1 gain from reranking** on this small corpus. Its median retrieval time increased from 11.79 ms for hybrid search to 51.99 ms with reranking. These are development measurements. The challenge cases informed the evidence rules and cannot establish accuracy on unseen documents.

[Benchmark methodology](docs/BENCHMARKS.md) · [Verification record](docs/TESTING.md) · [Challenge questions](tools/challenge.json)

## Optional generation and tracing

On Windows, run the following to download Qwen2.5 1.5B and start Ollama inside Docker.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1 -WithLLM
```

On Linux or macOS, start the default services first.

```sh
docker compose --profile llm up -d ollama
docker compose exec ollama ollama pull qwen2.5:1.5b
GENERATOR=ollama docker compose up -d --wait api
docker compose exec -T api python -m tools.live
```

Invalid output or a timeout can trigger extractive fallback. Check each section's mode. To opt into Langfuse Cloud EU, set LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY in your private .env and restart in the chosen mode. Look for quill.query observations. The application reports timing, mode, status and usage without including prompts or passages in its tracing fields. Extractive token counts are estimates.

## Operating limits

Quill targets small local workspaces. It scores the visible corpus with exact vector search and computes BM25 in Python. Sequential questions add latency. A valid citation identifies a passage but cannot guarantee every generated claim. Review source text before acting on it.

Keep the loopback binding and private .env. Read the [security review](docs/SECURITY.md) before considering shared deployment. Stop the stack with `docker compose --profile llm down` to preserve database and model volumes.

[Setup and troubleshooting](docs/OPERATIONS.md) · [API reference](docs/API.md) · [Model licenses and checksums](models/NOTICE.md)
