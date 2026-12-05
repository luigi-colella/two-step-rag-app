# Failure-mode catalogue

Every failure mode the system handles, with the test that proves it ([ADR-0025](adr/0025-quality-gates-with-pre-push-as-the-blocking-gate.md)). A new failure mode gets a row and a test in the same commit. "Test" is filled in when the test lands; an empty cell means the mode is not covered yet.

| ID | Failure mode | Expected behaviour | Test |
|---|---|---|---|
| FM-01 | File extension is not `.md`/`.markdown` | Rejected: "Not a Markdown file" | `backend/tests/failure_modes/test_fm01_not_markdown.py` |
| FM-02 | File larger than 5 MB | Rejected: "File exceeds 5 MB" | `backend/tests/failure_modes/test_fm02_file_too_large.py` |
| FM-03 | Empty file (or only BOM/whitespace) | Rejected: "File is empty" | `backend/tests/failure_modes/test_fm03_empty_file.py` |
| FM-04 | File contains NUL bytes | Rejected: "File contains binary data" | `backend/tests/failure_modes/test_fm04_binary_data.py` |
| FM-05 | File is not valid UTF-8 | Rejected: "File is not UTF-8 encoded" | `backend/tests/failure_modes/test_fm05_not_utf8.py` |
| FM-06 | Same content as an existing Document (incl. CRLF, BOM, trailing-space, NFC variants) | Rejected: "Same content as X" | `backend/tests/failure_modes/test_fm06_duplicate_content.py` |
| FM-07 | Two identical uploads at the same time | Exactly one accepted | `backend/tests/failure_modes/test_fm07_concurrent_identical_uploads.py` |
| FM-08 | `<script>` in raw HTML | Pending Upload; removed after confirmation | `backend/tests/failure_modes/test_fm08_script_in_raw_html.py` |
| FM-09 | `<script>` inside a code block or inline code | Left untouched, no confirmation | `backend/tests/failure_modes/test_fm09_script_in_code.py` |
| FM-10 | Unclosed `<script>` | Confirmation states the number of lines removed | `backend/tests/failure_modes/test_fm10_unclosed_script.py` |
| FM-11 | Confirmation after the Pending Upload expired | Rejected: "Upload expired, please upload again" | `backend/tests/failure_modes/test_fm11_expired_pending_upload.py` |
| FM-12 | Invalid YAML front matter | Treated as text; upload proceeds | `backend/tests/failure_modes/test_fm12_invalid_front_matter.py` |
| FM-13 | Gemini returns 429 or times out during ingestion | Retried with backoff; `failed` after max attempts | `backend/tests/failure_modes/test_fm13_transient_embedding_failure.py` |
| FM-14 | Gemini rejects content permanently | `failed` with reason, no retry | `backend/tests/failure_modes/test_fm14_permanent_embedding_failure.py` |
| FM-15 | Database unavailable during ingestion | Retried with backoff; if still down after the last attempt the job is requeued, dead-lettered by the delivery limit, and reconciled later | `backend/tests/failure_modes/test_fm15_database_unavailable_during_ingestion.py` |
| FM-16 | RabbitMQ unavailable when publishing an ingest job | Transaction rolled back; user sees an error | `backend/tests/failure_modes/test_fm16_broker_unavailable_when_publishing.py` |
| FM-17 | Commit fails after the ingest job was published | Worker discards the job after the lookups of FM-18 | `backend/tests/failure_modes/test_fm17_commit_failed_after_publish.py` |
| FM-18 | Ingest job arrives before the Document row is visible | Retried after 2, 4, 8 s | `backend/tests/failure_modes/test_fm18_job_before_document_visible.py` |
| FM-19 | Worker crashes during ingestion | Job redelivered; re-indexing is idempotent | `backend/tests/failure_modes/test_fm19_worker_crash_during_ingestion.py` |
| FM-20 | Poison message | Dead-lettered after the delivery limit; Document marked `failed` by reconciliation | `backend/tests/failure_modes/test_fm20_poison_message.py` |
| FM-21 | Ingest job lost (never delivered) | Reconciliation republishes the Document | |
| FM-22 | Duplicate scheduled job | Skipped via `job_runs` idempotency key | |
| FM-23 | Stale scheduled job (worker was down) | Skipped (expiration / `scheduled_at` check) | |
| FM-24 | Scheduler or worker down | `/readyz` reports degraded | |
| FM-25 | No chunk passes the retrieval cutoff | Answer Status "Not found" | |
| FM-26 | Answer without citations, or citing a chunk not retrieved | Answer Status "Unsupported" with warning | |
| FM-27 | Prompt injection inside a Document | Treated as data; instructions not followed | |
| FM-28 | Document deleted while an answer citing it is streaming | Answer completes; citation shown as "Deleted document" | |
| FM-29 | Conversation cites a deleted Document | "Deleted document" label and "Ask again" alert | |
| FM-30 | A step of Document deletion fails | Whole deletion rolled back | `backend/tests/failure_modes/test_fm30_document_deletion_rolled_back.py` |
| FM-31 | Per-IP rate limit exceeded | HTTP 429 with a clear message | `backend/tests/failure_modes/test_fm31_rate_limit_exceeded.py` |
| FM-32 | Gemini quota exhausted during a Question | Clear message: "The AI service quota is exhausted, try again later" | |
| FM-33 | Streaming client disconnects and reconnects | Stream resumes from the replay buffer | |
| FM-34 | Published message is unroutable (missing queue) | Publisher raises an error; nothing is lost silently | `backend/tests/failure_modes/test_fm34_unroutable_message.py` |
| FM-35 | Database unreachable when the api checks its readiness | `/readyz` answers 503 `degraded` naming the database; `/healthz` stays 200 | `backend/tests/failure_modes/test_fm35_readyz_database_unavailable.py` |
