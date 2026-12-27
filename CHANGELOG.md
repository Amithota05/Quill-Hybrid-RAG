# Quill v2.0.0

Quill can now answer up to eight questions in one turn, cite PDF pages and Word table rows, and decline individual questions when the sources are insufficient.

## Highlights

- Run each question through the same read-only LangGraph workflow. Follow-ups can use earlier answers in the turn.
- Stream completed sections and deduplicate shared passage references in the final JSON.
- Upload multiple files, with text PDF and DOCX support alongside TXT and Markdown.
- Inspect per-question mode, latency, usage and memory. Review the source behind each answer.
- Run a 43-request mixed-format regression challenge with competing policies, similar identifiers and unsupported questions.
- Improve the Windows startup retry when the Ollama container is still starting. Validate the bundled PDF's cross-reference table in tests.

## Upgrade

Keep your existing .env and PostgreSQL volume. Pull the release into the same checkout and rerun the [startup script](README.md#quick-start). Setup adds a nullable location column. Older citations keep their passage numbers. Redis sessions may require a new sign-in.

## Known limits

Image-only PDFs need OCR. DOCX extraction targets standard body paragraphs and tables. English question decomposition is rule-based. Sequential generation adds latency for longer batches. See the [measurements](docs/BENCHMARKS.md) and [security boundaries](docs/SECURITY.md).
