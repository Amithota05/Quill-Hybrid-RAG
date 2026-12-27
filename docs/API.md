# API guide

All endpoints except registration, sign-in, the signed webhook, health, UI assets and the OpenAPI schema need the session cookie. For writes send the exact Origin and X-Quill header with value 1. Authenticated writes also carry X-CSRF from the current session. Use application/json unless uploading a file. See [the smoke test](../tools/live.py) for a complete client.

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

## Ask a question

Send JSON to `POST /api/ask`. Omit thread for a new conversation. For a follow-up, include the thread UUID returned by the previous request.

```json
{
  "question": "How long are backups retained? How often are they taken?"
}
```

The response includes the combined answer, thread, status, tool, mode, latency_ms, usage, memory_used, citations and sections. For a single question, sections is empty. Multi-question responses use one-based references into the combined citation list. References can repeat across sections.

| Status | Meaning |
|---|---|
| answered | Supported response, possibly with a catalog section |
| catalog | Only source listing requests |
| partial | Some sections lacked evidence |
| insufficient_evidence | No section had enough evidence |

## Stream a turn

Send the same body to `POST /api/stream`. Use a streaming HTTP client that supports POST and the required headers. Read blank-line-separated SSE frames.

| Event | Handling |
|---|---|
| stage | Display workflow progress |
| section | Render one provisional answer for a multi-question request |
| delta | Append fragments of the combined answer if the client is not already displaying sections |
| result | Replace provisional UI with the committed response and final citations |
| error | Stop processing and refresh history before deciding whether to retry |

Deltas arrive after generation. A section can appear before other questions finish. See the [browser client](../app/static/app.js) and [upload example](../tools/challenge.py).

A 413 indicates an invalid or oversized request length. A 415 indicates an unsupported media type. A 422 indicates invalid input or an unreadable document. A 429 indicates a quota or parser capacity limit. Uploads use raw bytes rather than multipart form data.
