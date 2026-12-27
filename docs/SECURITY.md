# Security review

Quill is a local portfolio application for trusted development machines. Use fictional or public sample data. Open registration, local HTTP, and a single shared deployment are intentional development defaults. Keep the loopback binding. The containers and whoever controls the Docker host belong to the trust boundary.

| Concern | Implemented control | Where to check |
|---|---|---|
| 1. SQL injection | psycopg parameters for user values. Fixed roles and identifiers are quoted through psycopg.sql. The model has no arbitrary SQL tool. | db.py, bootstrap.py, retrieve.py, test_questions_are_data |
| 2. XSS | Text nodes for uploads, questions, answers, JSON and filenames. No Markdown execution, inline scripts or third-party JS. CSP and nosniff. | app.js, main.py, browser_check.py |
| 3. CSRF | Strict Origin plus X-Quill on browser writes. Signed-in mutations also need the random session-specific X-CSRF value from /api/me. The hook uses its own signature. | security.py, test_access_and_headers |
| 4. Upload validation | Raw text body, extension and MIME checks, UTF-8 decoding, control-character rejection, size and passage quotas. PDF and DOCX use a bounded child parser. No URL import. | sources.py, uploads.py, read_file.py, test_v2.py |
| 5. Object access | Identity comes from the session. Documents, citations and conversations are owner-scoped. Foreign identifiers return 404. | test_isolation, test_delete_removes_cited_turns |
| 6. Rate limits | Atomic Redis counter and expiration. Per minute limits are 20 authentication attempts per address, 90 other writes per address, 8 logins per name, 6 MFA or deletion attempts per user and 30 questions per user. | security.py, main.py, test_limit |
| 7. JWT | 256 random bits, HS256 allowlist, issuer, audience, expiration, random jti, per-account generation and Redis revocation. One hour, no refresh token. | signed_in, issue |
| 8. Server-side credentials | Seven generated secrets. Compose passes selected values to each service. Worker receives only its own database credentials. Build context excludes .env. | compose.yaml, .dockerignore |
| 9. Passwords | Salted Argon2id, 64 MiB, three iterations, parallelism two. Dummy verification on unknown names. | security.py, test_rls |
| 10. MFA | Optional TOTP via locally generated QR, encrypted seeds, password recheck, five-minute enrollment, single-use step and invalidation of older sessions. | test_totp_and_revocation |
| 11. CORS | Same-origin UI. No cross-origin grants. Trusted host checks and disabled proxy header trust. | main.py |
| 12. Browser storage | JWT is HttpOnly and SameSite Strict. Secure flag and HSTS when ORIGIN uses HTTPS. CSRF token lives in page memory. | security.py, app.js |
| 13. Server permissions | Separate non-superuser API and worker roles. A dedicated setup job handles DDL. Graph tools use read-only transactions. | schema.sql, test_database_read_only |
| 14. RLS | FORCE RLS on accounts, documents, chunks and turns. Transaction-local owner. Missing scope sees no data. A restricted SECURITY DEFINER function leases queue IDs. | schema.sql, test_rls |
| 15. Webhooks | HMAC-SHA256 over timestamp, a dot and exact request bytes. Constant-time comparison, five-minute clock tolerance and 610-second Redis replay lock. | /hooks/ingest, test_webhook |
| 16. SSRF | No user-controlled destination or URL fetcher. Generator uses a fixed local host, with proxies and redirects off. Optional Langfuse uses the EU cloud endpoint. | engine.py |
| 17. Source maps | No bundler, source maps or public source directories. Browser JavaScript is public by design. | static/, test_access_and_headers |
| 18. Default credentials | No pre-created user or hardcoded deployment password. Randomized first-run configuration. | start.ps1, start.sh |
| 19. Log safety | No Uvicorn access log. Errors use exception class names, validation input is suppressed and traces omit prompts, identity and answers. | test_langfuse_sdk_exports_without_cloud |
| 20. Dependency risk | Locked Python versions, checksum verification for model files, runtime pip-audit in CI and weekly update checks. | requirements.txt, Dockerfile, .github |

## Document parsing

Quill starts at most two readers per API process. Each receives bytes over stdin with a minimal environment, a 10-second CPU limit, a 15-second timeout and a 512 MiB address-space limit. The application checks extension, content type, PDF signature or DOCX structure, and caps extracted text. DOCX processing rejects DTDs, traversal names, known macro and embedded object paths, encrypted entries, more than 512 entries or more than 24 MiB of declared expansion. It reads the raw XML without extracting ZIP members to disk or following relationships.

These controls limit resource use. The subprocess shares the container identity, filesystem and network namespace. Treat it as a parser with limits, without the isolation of a dedicated sandbox. Use stronger isolation and malware scanning before accepting untrusted public uploads.

## Webhook contract

The operator-only integration accepts a POST with JSON fields owner (account UUID from /api/me), name and text. Sign the exact UTF-8 payload with the ASCII value of WEBHOOK_SECRET. Send decimal Unix seconds in X-Timestamp and lowercase hex HMAC in X-Signature. Use a different timestamp when retrying. The signed sender is trusted to select a workspace. Keep its key away from browsers. A valid duplicate document returns the existing job. The test suite includes a working sender and checks altered, old and replayed bodies.

## Residual risks

- An application with database credentials can explicitly set the transaction owner. RLS here protects against missing query filters. It cannot contain a compromised server or a privileged operator.
- Redis holds temporary sessions, quotas and replay markers. A restart signs users out and clears those records. The webhook also uses per-owner content deduplication. Redis failure rejects authenticated writes.
- TOTP has no automated recovery. Save the setup key offline. Keep .env private and backed up separately. Losing MFA_KEY makes existing seeds unreadable. Rotating a database password requires updating the role and configuration together.
- The optional evaluation lock includes Pillow 13.0.0 through RAGAS. The scan flagged [CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) without a fixed version in the package index used. The eval image removes the affected native ImageMath extension and sends fixed synthetic documents to the API for parsing and scores text. Version scanners may still report it. Replace the lock once a patched compatible release is available. The serving image excludes Pillow and RAGAS.
- Document text is untrusted. The generator can make mistakes or follow malicious prose. It cannot execute tools. The backend validates citation indices, which cannot prove every statement follows from its source. Check the displayed evidence.
- Before hosting publicly, add TLS and a trusted proxy configuration, managed secrets, registration and recovery controls, load testing, backup and restore drills, network isolation, container image scanning and a separate independent review. Container base tags can move. Pin reviewed digests for deployment.

References include [OWASP password storage](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html), [OWASP CSRF prevention](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html) and [PostgreSQL row security](https://www.postgresql.org/docs/17/ddl-rowsecurity.html).
