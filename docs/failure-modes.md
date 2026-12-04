# Failure-mode catalogue

Every failure mode the system handles, with the test that proves it ([ADR-0025](adr/0025-quality-gates-with-pre-push-as-the-blocking-gate.md)). A new failure mode gets a row and a test in the same commit. "Test" is filled in when the test lands; an empty cell means the mode is not covered yet.

| ID | Failure mode | Expected behaviour | Test |
|---|---|---|---|
| FM-01 | File extension is not `.md`/`.markdown` | Rejected: "Not a Markdown file" | |
| FM-02 | File larger than 5 MB | Rejected: "File exceeds 5 MB" | |
| FM-03 | Empty file (or only BOM/whitespace) | Rejected: "File is empty" | |
| FM-04 | File contains NUL bytes | Rejected: "File contains binary data" | |
| FM-05 | File is not valid UTF-8 | Rejected: "File is not UTF-8 encoded" | |
| FM-06 | Same content as an existing Document (incl. CRLF, BOM, trailing-space, NFC variants) | Rejected: "Same content as X" | |
| FM-07 | Two identical uploads at the same time | Exactly one accepted | |
| FM-08 | `<script>` in raw HTML | Pending Upload; removed after confirmation | |
| FM-09 | `<script>` inside a code block or inline code | Left untouched, no confirmation | |
| FM-10 | Unclosed `<script>` | Confirmation states the number of lines removed | |
| FM-11 | Confirmation after the Pending Upload expired | Rejected: "Upload expired, please upload again" | |
| FM-12 | Invalid YAML front matter | Treated as text; upload proceeds | |
| FM-13 | Gemini returns 429 or times out during ingestion | Retried with backoff; `failed` after max attempts | |
| FM-14 | Gemini rejects content permanently | `failed` with reason, no retry | |
| FM-15 | Database unavailable during ingestion | Retried; `failed` or reconciled later | |
| FM-16 | RabbitMQ unavailable when publishing an ingest job | Transaction rolled back; user sees an error | |
| FM-17 | Commit fails after the ingest job was published | Worker discards the job after short retries | |
| FM-18 | Ingest job arrives before the Document row is visible | Retried after 2, 4, 8 s | |
| FM-19 | Worker crashes during ingestion | Job redelivered; re-indexing is idempotent | |
| FM-20 | Poison message | Dead-lettered after the delivery limit; Document marked `failed` by reconciliation | |
| FM-21 | Ingest job lost (never delivered) | Reconciliation republishes the Document | |
| FM-22 | Duplicate scheduled job | Skipped via `job_runs` idempotency key | |
| FM-23 | Stale scheduled job (worker was down) | Skipped (expiration / `scheduled_at` check) | |
| FM-24 | Scheduler or worker down | `/readyz` reports degraded | |
| FM-25 | No chunk passes the retrieval cutoff | Answer Status "Not found" | |
| FM-26 | Answer without citations, or citing a chunk not retrieved | Answer Status "Unsupported" with warning | |
| FM-27 | Prompt injection inside a Document | Treated as data; instructions not followed | |
| FM-28 | Document deleted while an answer citing it is streaming | Answer completes; citation shown as "Deleted document" | |
| FM-29 | Conversation cites a deleted Document | "Deleted document" label and "Ask again" alert | |
| FM-30 | A step of Document deletion fails | Whole deletion rolled back | |
| FM-31 | Per-IP rate limit exceeded | HTTP 429 with a clear message | |
| FM-32 | Gemini quota exhausted during a Question | Clear message: "The AI service quota is exhausted, try again later" | |
| FM-33 | Streaming client disconnects and reconnects | Stream resumes from the replay buffer | |
| FM-34 | Published message is unroutable (missing queue) | Publisher raises an error; nothing is lost silently | |
| FM-35 | Database unreachable when the api checks its readiness | `/readyz` answers 503 `degraded` naming the database; `/healthz` stays 200 | `backend/tests/failure_modes/test_fm35_readyz_database_unavailable.py` |
