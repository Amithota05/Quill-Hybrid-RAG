# Verification record

The [CI workflow](../.github/workflows/ci.yml) runs the Docker smoke test, application suite, dependency audit and both evaluation sets. Check the [Actions history](https://github.com/Amithota05/Quill-Hybrid-RAG/actions/workflows/ci.yml) for the result on a specific commit. The full suite includes a strict check of the sample PDF to catch offset changes caused by line-ending conversion.

The [merged v2 workflow](https://github.com/Amithota05/Quill-Hybrid-RAG/actions/runs/52144050342) passed the Docker tests, runtime audit and both evaluation jobs on commit `aaf932f`. The strict PDF regression test was added afterwards.

## What the checks measure

- **Service tests** exercise authentication, owner isolation, read-only transactions, signed uploads, conversation history, deletion and streaming against running services.
- **Retrieval and grounding tests** check ranking, temporal facts, invalid references, fallback, per-question limits and multi-file citations.
- **Evaluation** uses disposable accounts. The original set checks ten labeled questions and three refusals. The challenge checks mixed files, separate unsupported queries and multi-question batches. Its ten diagnostic probes are reported separately. CI checks probe count without requiring a particular probe score.
- **Browser tests** cover desktop and mobile. They run separately from CI. The README screenshot is a browser replay using a recorded application response.

See the [measurement notes](BENCHMARKS.md) for the distinction between the local Docker run, original benchmark and offline evaluation. The in-memory replay does not test live database permissions, network behavior or Redis. No public deployment, load-test result or independent penetration test is claimed.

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
