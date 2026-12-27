# Retention and frequency checks

The backup policy fixture states two separate facts in one passage. The backup schedule is every six hours and retention is thirty days. A valid passage ID can support an incorrect answer if the generator substitutes the schedule for retention.

The updated answer stage distinguishes English retention questions from frequency questions. When it identifies one relevant statement, it sends that statement to Ollama and keeps the full source passage for inspection. The current turn determines which relation to answer. Previous context can still identify the subject. If an explicit duration or its unit conflicts with the statement, Quill returns the original statement in extractive mode. If Ollama returned token counts they are preserved for telemetry. ONNX Runtime telemetry is disabled.

This is a targeted heuristic for simple temporal facts. Ambiguous requests without a clear statement continue through the normal answer path. It cannot prove arbitrary generated claims. Previously stored answers remain in chat history, so start a new chat for manual verification.

## Verification

The original 33 checks plus nine regression cases passed in both extraction and local Ollama modes using separate FastAPI and worker processes, PostgreSQL with pgvector, and Redis. The regression suite explicitly injects an incorrect six-hour retention answer, varies values and units, reverses sentence order, and checks follow-up behavior. Local tests used native Linux processes. The Windows Docker deployment should be verified after updating the API image.

After rebuilding the running API, run the following from the project root.

```powershell
docker compose exec -T api python -m tools.live
docker compose --profile test run --rm --build tests
```

The test container calls the running API. Rebuilding only the test image leaves the old server code active. No database migration or reindexing is needed.
