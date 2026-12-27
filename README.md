# Quill v2 • Hybrid RAG and agentic knowledge engine

Ask a question about your own runbooks and inspect the actual passage behind each answer. Quill runs locally with FastAPI, LangGraph, PostgreSQL + pgvector, Redis, ONNX Runtime and Docker Compose. It includes a responsive browser UI and a four-document synthetic incident-management handbook.

**[Upgrade an existing installation or try the v2 demo](docs/V2.md)**

Send up to eight questions together. Quill answers each one separately, shows the supporting PDF page or Word table row, and marks unsupported questions individually. The challenge set tests conflicting policies, look-alike error codes and follow-ups across documents.

![Quill showing two cited answers and one unsupported question](docs/quill-v2.png)

**Try it.** Ask “How long are backups retained?” and then “How often are they taken?” in the same chat. You should find 30 days and 6 hours. Open a citation to see its full passage and ranking signals. Inspect JSON exposes the exact API response.

## Windows quick start

Use Docker Desktop with Linux containers, PowerShell and a current Docker Compose v2 or later. The intended development target is an x86-64 computer with AVX2. Allow several GB of free disk space. Give Docker around 4 GB of RAM for the default services and more for generation. Internet access is required to build images. The archive already contains both retrieval models. You need no paid AI key or host Python installation.

1. Extract the ZIP. In VS Code open the folder containing start.ps1, Dockerfile and compose.yaml.
2. Start Docker Desktop. Open a PowerShell terminal in that folder.
3. Run the commands below. The initialization script creates a private .env only if missing. It validates Compose, builds the services, waits for health checks, asks a question in a disposable account and deletes that account.

```powershell
docker version
docker compose version
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1
```

On Linux or macOS with OpenSSL, run `sh start.sh`. The script uses the same stack. For non-x86 systems, use a compatible amd64 Docker environment and expect slower emulation.

Open [http://localhost:8080](http://localhost:8080). Use the exact host because browser writes enforce Origin. Create an account with a 3–32 character username and at least 12 password characters. Select **Load sample handbook**, wait for four indexed sources, and choose a suggested question. Add text PDFs or DOCX documents up to 5 MiB each, or UTF-8 TXT and MD files up to 64 KiB each. Scans require OCR before upload. Each account supports 32 files of up to 160 passages each. See [format limits](docs/V2.md#file-handling).

Enable optional MFA from the left menu. Re-enter your password, save the setup key privately, scan the QR in an authenticator app and enter a six-digit code. Upon signing back in use a fresh code. There are no default credentials or automatic recovery.

## Choose the answer mode

- **Default extractive mode** selects relevant text from indexed passages. The answer contains source markers, and the UI shows the original passage. The dense encoder and cross-encoder are both real neural models. The default path runs without a generative LLM.
- **Optional generative mode** runs Qwen2.5 1.5B locally in Ollama. With Docker Desktop running, use the following command. It downloads the additional Ollama image and about 1 GB of model weights. The smoke test checks that the response mode is ollama. The service can fall back to extraction on timeout or invalid output.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1 -WithLLM
```

The switch applies to this launch. To return to extractive mode run the ordinary script again and optionally stop the model with `docker compose --profile llm stop ollama`. For a shell other than PowerShell, start the default app first, then run the following.

```bash
docker compose --profile llm up -d ollama
docker compose exec ollama ollama pull qwen2.5:1.5b
GENERATOR=ollama docker compose up -d --wait api
docker compose exec -T api python -m tools.live
```

## Architecture

```mermaid
flowchart TD
  UI["Browser"] --> API["FastAPI"]
  API --> R["Redis sessions and limits"]
  API --> J["PostgreSQL document queue"]
  J --> W["Ingestion worker"]
  W --> P["Chunks and pgvector"]
  API --> G["LangGraph planner"]
  G --> C["List sources"]
  G --> S["Search sources"]
  P --> S
  S --> B["BM25"]
  S --> D["Cosine similarity"]
  B --> F["Reciprocal rank fusion"]
  D --> F
  F --> X["Cross-encoder"]
  X --> A["Answer or abstain"]
  C --> T["Store turn and return JSON or SSE"]
  A --> T
```

**Ingestion.** Uploads are validated, hashed and deduplicated per owner. A worker claims queued jobs with SKIP LOCKED. Paragraphs split into chunks of up to 650 characters with a 75-character overlap for long paragraphs. The worker embeds title and text with all-MiniLM-L6-v2, normalizes the mean-pooled vectors and atomically publishes 384-dimensional embeddings. Lease expiration and attempt checks protect against interrupted workers.

**Retrieval.** A scoped read-only transaction retrieves visible chunks in exact cosine order. Python computes BM25 over that same snapshot. Each method nominates up to 16 candidates. Reciprocal rank fusion uses a constant of 60. The cross-encoder ms-marco-MiniLM-L-6-v2 reranks up to ten candidates. The evidence gate uses a logit floor of −4 and requires keyword support or a cosine similarity of at least 0.23. Up to three close candidates are retained. These heuristics need calibration for a different corpus.

**Conversation.** The graph routes to one of two read-only tools. The planner uses a prior answered turn and its source title when it recognizes a follow-up. It includes a small English normalization for “rollback”. The graph cannot execute shell commands, call arbitrary URLs or generate SQL. A separate persistence step writes the validated response. SSE sends graph stages during processing, then short answer chunks and a final structured result. It does not forward raw model tokens during decoding.

**Telemetry.** Every response includes workflow latency and input/output counts. Extractive counts are approximate MiniLM WordPiece counts for the query and answer, limited to the encoder window. Ollama reports its own generation counts. Latency excludes final persistence and transport. To opt into Langfuse Cloud EU, add LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY to the generated .env file and rerun the startup command. Check for quill.query observations. A dedicated OpenTelemetry provider exports model, usage, latency, mode and status without prompts or document text. The local tests use an in-memory exporter. Cloud delivery needs your own project keys.

## Verify and evaluate

Run these commands in **default mode** after startup. Each test service builds independently. The evaluation image has additional dependencies.

```powershell
docker compose ps -a
docker compose exec -T api python -m tools.live
docker compose --profile test run --rm --build tests
docker compose --profile eval run --rm --build evaluate
docker compose --profile eval run --rm --build evaluate python -m tools.challenge
```

The final command runs the [43-request mixed-format challenge](docs/V2.md#evaluation). The table below covers the original 10-question evaluator.

The setup service should exit successfully with code 0. The API, cache, worker and database should be healthy. The RAGAS evaluator uses a disposable sample account. It measures ID-based context recall over **final cited passages** and ROUGE-L F1 against reference answers. It also checks three unsupported questions. There is no external judge or evaluation key. RAGAS 0.4.4 may print legacy metric import warnings. Its version is pinned.

| Extractive regression set | Observed |
|---|---:|
| Expected cited passage present | 10/10 |
| Mean ID-based context recall | 1.000 |
| Mean ROUGE-L F1 | 0.832 |
| Unsupported questions declined | 3/3 |

See [per-question results](docs/evaluation.json) and [verification notes](docs/TESTING.md). This is a small, curated regression set with known answers. The results cannot establish general accuracy or performance at scale.

## API guide

All endpoints except registration, sign-in, the signed webhook, health, UI assets and the OpenAPI schema need the session cookie. For writes send the exact Origin and X-Quill header with value 1. Authenticated writes also carry X-CSRF from the current session. Use application/json unless uploading a file. See [the smoke test](tools/live.py) for a complete client.

| Method | Path | Purpose |
|---|---|---|
| GET | /health | Check role, data store and cache availability |
| POST | /api/register, /api/login, /api/logout | Manage a session |
| GET | /api/me | Account information and CSRF token |
| POST | /api/mfa/start, /api/mfa/confirm | Password-confirmed TOTP enrollment |
| POST | /api/sample | Queue the sample handbook |
| POST | /api/upload?name=Runbook.md | Send raw TXT, MD, PDF or DOCX bytes with matching content type |
| GET, DELETE | /api/docs, /api/docs/{id} | List jobs or remove a source and turns citing it |
| POST | /api/ask, /api/stream | Submit question and optional thread UUID, receive JSON or SSE |
| GET, DELETE | /api/threads, /api/threads/{id} | List, open or remove conversations |
| POST | /api/account/delete | Remove the caller's account and data after reauthentication |
| POST | /hooks/ingest | Signed operator integration described in the security guide |

## Troubleshooting

- **Docker cannot connect**. Start Docker Desktop in Linux container mode. Confirm that docker version shows a server section.
- **Port 8080 is occupied**. Add PORT=8081 and ORIGIN=http://localhost:8081 on separate lines in .env. Run the script again. Use that exact address.
- **403 on writes**. Check the browser origin, including hostname and port. Refresh to renew the page's CSRF value after another tab signs in.
- **429**. Wait one minute before rerunning tests or attempting another login.
- **The worker is unhealthy**. Run `docker compose logs --tail 80 worker setup api`. Check CPU compatibility, memory and checksums. Never paste private credentials or the contents of .env into an issue.
- **Existing database refuses a password**. Restore the matching .env from your private backup. Avoid deleting volumes to troubleshoot.
- **Model unavailable**. Check `docker compose --profile llm exec ollama ollama list` and rerun the LLM startup command. Use default mode on low-memory machines.
- **Stop** with `docker compose --profile llm down`. PostgreSQL documents and conversations remain in the named volume. Redis sessions expire on restart. Run the script again to resume.

Read the [security review](docs/SECURITY.md), [interview guide](docs/INTERVIEW.md) and [model notices](models/NOTICE.md) before publishing. No real employer documents, private keys or sample credentials belong in this repository.

## First publication from PowerShell

If you already have a Git remote, use the [upgrade guide](docs/V2.md) and open a pull request on your existing repository.

Create an empty GitHub repository named Quill-Hybrid-RAG. Leave GitHub's README, license and gitignore options unchecked. From the extracted project folder run the commands below. Replace YOUR_USERNAME with your own GitHub username.

```powershell
git init -b main
git add .
git check-ignore .env
git diff --cached --name-only
git commit -m "Build Quill hybrid retrieval, cited answers and evaluation"
git remote add origin https://github.com/YOUR_USERNAME/Quill-Hybrid-RAG.git
git push -u origin main
```

The ignore check should print .env and the staged file list should omit it. Verify the two model files and the CI workflow are staged. Open the Actions tab after pushing. The integration job builds the services, executes the smoke and regression tests and audits runtime Python dependencies.
