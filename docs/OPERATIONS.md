# Troubleshooting

- **Docker cannot connect**. Start Docker Desktop in Linux container mode. Confirm that docker version shows a server section.
- **Port 8080 is occupied**. Add PORT=8081 and ORIGIN=http://localhost:8081 on separate lines in .env. Run the script again. Use that exact address.
- **403 on writes**. Check the browser origin, including hostname and port. Refresh to renew the page's CSRF value after another tab signs in.
- **429**. Wait one minute before rerunning tests or attempting another login.
- **The worker is unhealthy**. Run `docker compose logs --tail 80 worker setup api`. Check CPU compatibility, memory and checksums. Never paste private credentials or the contents of .env into an issue.
- **Existing database refuses a password**. Restore the matching .env from your private backup. Avoid deleting volumes to troubleshoot.
- **Model unavailable**. Check `docker compose --profile llm exec ollama ollama list` and rerun the LLM startup command. Use default mode on low-memory machines.
- **Stop** with `docker compose --profile llm down`. PostgreSQL documents and conversations remain in the named volume. Redis sessions expire on restart. Run the script again to resume.

Read the [security review](SECURITY.md) and [model notices](../models/NOTICE.md). Keep private data and credentials out of the repository.
