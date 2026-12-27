# Verification record

## v2 development checks

The original 42 tests, smoke test and seven-question replay passed during development on native PostgreSQL, pgvector, Redis, API and worker processes. Subsequent full-stack and Ollama runs were interrupted by an external telemetry approval block. Docker Engine was unavailable on the build host.

For the final revision, IP sockets were disabled. An in-process FastAPI test harness used synthetic identities, in-memory persistence and NumPy cosine similarity in place of the PostgreSQL query. It ran the real parsers, ONNX models, BM25, fusion, LangGraph, extractive answers and SSE. 58 tests passed in this subset. This excludes the live service module and Redis test. Desktop and mobile Chromium checks used a replayed API stream, including citation locations and reopening a conversation. The full suite and evaluation commands in [V2.md](V2.md) are the integration checks for your checkout.

The [offline challenge report](challenge-development.json) records this limited environment. The ten harder probes went from 4 to 10 passing after changes to scope checks and sentence selection. The cases were used for development. Exact fixture scores cannot predict performance on unseen documents or in Ollama mode.

## v1 verification history

Local checks used Linux x86-64, Python 3.12.16, PostgreSQL 17.12 with pgvector 0.8.0, Redis 8.0.2 and ONNX Runtime. Authentication was exercised with SCRAM database credentials and a password-protected Redis server. The checks used isolated, disposable databases and synthetic data.

| Check | Outcome |
|---|---|
| Fresh Python environment | Installed the runtime and test locks with pip. pip check passed. |
| Secrets and Compose | Ran PowerShell 7.6.9 with -InitOnly. Docker Compose 2.40.3 parsed all profiles. |
| Database setup | Provisioning was applied twice before app startup. The API and ingestion processes used distinct restricted roles. |
| Smoke test | Passed over live HTTP with a separate worker. Created and removed a temporary account, indexed four documents, streamed a cited answer and read back history. |
| Automated suite | 33 checks passed in repeated runs after fixes. Includes RLS, CSRF, alternate owners, JWT rejection, MFA enrollment and replay rejection, signed hooks, concurrent uploads, read-only transactions, fallback and deletion. |
| Browser | Chromium at 1380×850 and 390×844. Account creation, demo indexing, streaming, citation expansion, follow-up, literal markup, MFA setup QR, sign-out, sign-in and cleanup passed. |
| Failure injection | In a disposable database the first embedding call raised an exception. A second lease was abandoned and expired. The third attempt published exactly the expected two chunks and marked the job ready. |
| Generation | Local Ollama 0.40.26 with qwen2.5:1.5b produced cited answers for backup retention and rollback criteria. Verified mode and provider token counts. The full 10-question scorecard uses extraction. |
| Evaluation | Real RAGAS 0.4.4 metrics on ten reference questions and three abstention checks. Repeated with the unused Pillow ImageMath extension removed. See evaluation.json. |
| Langfuse | Real SDK generation span exported to in-memory OpenTelemetry. Verified latency, usage and omission of private query text. No live Langfuse Cloud account was used. |
| Audit | No known vulnerabilities reported by pip-audit for the locked serving requirements during the check. The separate evaluation lock has a Pillow advisory, mitigated in the evaluation image. See SECURITY.md. |
| Static checks | Ruff, JavaScript syntax, model SHA-256 fingerprints and Compose configuration passed. |

Docker Engine was unavailable in the build workspace. Container image builds, Compose runtime health, Windows Docker Desktop behavior, a hosted Langfuse dashboard and remote GitHub Actions were not verified here. The startup scripts and CI run integration checks to surface any environment-specific failures. No load or external penetration test is claimed.

## Reproduce the automated checks

Start in default mode following README.md. Run the smoke test, test profile and evaluation profile shown there. The test profile expects a running default stack. For the optional browser check from the host, use Python 3.12 with Playwright and Chromium installed in a development virtual environment.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install playwright==1.66.1
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe -m tools.browser_check
```

The browser script targets localhost:8080 unless ORIGIN is set in its process. It uses randomly named synthetic users. If interrupted, the test account may remain. Use a disposable development stack for testing. Repeated runs within one minute may hit authentication or write quotas.

## Defects caught during development

- The first sentence in a release passage contained the canary traffic share. Query normalization and sentence scoring now return the rollback condition. A regression test verifies both numbers.
- Body-size validation incorrectly rejected a bodyless DELETE. It now allows an omitted Content-Length on DELETE and still rejects chunked writes.
- A rank-fusion test expected the wrong winner. The corrected test documents the difference between 1/61 + 1/63 and 2/62.
- A new account with the same name could have shared a fixed session generation with an earlier account. Each registration now receives a fresh random generation.
- A fast follow-up could arrive while the sidebar was refreshing. The UI now refreshes recent chats independently, and the mobile test reopens the collapsed menu before signing out.
