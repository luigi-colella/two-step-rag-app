# Failure-mode catalogue

Every failure mode the system handles, with the test that proves it ([ADR-0025](adr/0025-quality-gates-with-pre-push-as-the-blocking-gate.md)). A new failure mode gets a row and a test in the same commit. "Test" is filled in when the test lands; an empty cell means the mode is not covered yet.

FM-36 to FM-50 are limits of the Markdown splitter ([ADR-0029](adr/0029-langchain-markdown-splitting-and-unsupported-markdown.md)), recorded so that a later phase can lift them. A rejection names each kind of element with its lines in the uploaded file, as in: "This file contains Markdown that is not supported yet: fenced code block (line 5), table (lines 12, 30). Remove or rewrite these parts and upload the file again." Below it is written "Rejected (unsupported Markdown)".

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
| FM-09 | `<script>` inside inline code | Left untouched, no confirmation (inside a code block: rejected, FM-36) | `backend/tests/failure_modes/test_fm09_script_in_code.py` |
| FM-10 | Unclosed `<script>` | Confirmation states the number of lines removed | `backend/tests/failure_modes/test_fm10_unclosed_script.py` |
| FM-11 | Confirmation after the Pending Upload expired | Rejected: "Upload expired, please upload again" | `backend/tests/failure_modes/test_fm11_expired_pending_upload.py` |
| FM-12 | Invalid YAML front matter | Treated as text; upload proceeds if that text is supported Markdown (a closing `---` right under a line makes a setext heading, FM-39) | `backend/tests/failure_modes/test_fm12_invalid_front_matter.py` |
| FM-13 | Gemini returns 429 or times out during ingestion | Retried with backoff; `failed` after max attempts | `backend/tests/failure_modes/test_fm13_transient_embedding_failure.py` |
| FM-14 | Gemini rejects content permanently | `failed` with reason, no retry | `backend/tests/failure_modes/test_fm14_permanent_embedding_failure.py` |
| FM-15 | Database unavailable during ingestion | Retried with backoff; if still down after the last attempt the job is requeued, dead-lettered by the delivery limit, and reconciled later | `backend/tests/failure_modes/test_fm15_database_unavailable_during_ingestion.py` |
| FM-16 | RabbitMQ unavailable when publishing an ingest job | Transaction rolled back; user sees an error | `backend/tests/failure_modes/test_fm16_broker_unavailable_when_publishing.py` |
| FM-17 | Commit fails after the ingest job was published | Worker discards the job after the lookups of FM-18 | `backend/tests/failure_modes/test_fm17_commit_failed_after_publish.py` |
| FM-18 | Ingest job arrives before the Document row is visible | Retried after 2, 4, 8 s | `backend/tests/failure_modes/test_fm18_job_before_document_visible.py` |
| FM-19 | Worker crashes during ingestion | Job redelivered; re-indexing is idempotent | `backend/tests/failure_modes/test_fm19_worker_crash_during_ingestion.py` |
| FM-20 | Poison message | Dead-lettered after the delivery limit; reconciliation takes the dead letter and marks the Document `failed`, unless its status changed after the job died (a Retry) | `backend/tests/failure_modes/test_fm20_poison_message.py` |
| FM-21 | Ingest job lost (never delivered) | Reconciliation republishes the Document once it is stuck (`DOCUMENTS_STUCK_AFTER_SECONDS`), with its next attempt number | `backend/tests/failure_modes/test_fm21_ingest_job_lost.py` |
| FM-22 | Duplicate scheduled job | Skipped via `job_runs` idempotency key | `backend/tests/failure_modes/test_fm22_duplicate_scheduled_job.py` |
| FM-23 | Stale scheduled job (worker was down) | Skipped (expiration / `scheduled_at` check) | `backend/tests/failure_modes/test_fm23_stale_scheduled_job.py` |
| FM-24 | Scheduler or worker down | `/readyz` reports degraded: `consumers` when a queue has no consumer, `scheduled_jobs` when a Job has not run for two intervals (counted from the api's start at the earliest) | `backend/tests/failure_modes/test_fm24_scheduler_or_worker_down.py` |
| FM-25 | No chunk passes the retrieval cutoff ([ADR-0030](adr/0030-retrieval-cutoff-on-similarity-or-keyword-match.md)) | Answer Status "Not found", without calling the chat model | `backend/tests/failure_modes/test_fm25_nothing_passes_the_retrieval_cutoff.py` |
| FM-26 | Answer without citations, or citing a chunk not retrieved | Answer Status "Unsupported" with warning | `backend/tests/failure_modes/test_fm26_answer_without_valid_citations.py` |
| FM-27 | Prompt injection inside a Document | Treated as data: the instructions never change and the Document's text stays inside its escaped source element; an Answer that follows it without citing is "Unsupported". Whether a model resists is measured by the evaluations | `backend/tests/failure_modes/test_fm27_prompt_injection_in_a_document.py` |
| FM-28 | Document deleted while an answer citing it is streaming | Answer completes; its Citation is stored without the Document (the final thread state has no Document fields for it) and shown as "Deleted document" | `backend/tests/failure_modes/test_fm28_document_deleted_while_streaming.py` |
| FM-29 | Conversation cites a deleted Document | "Deleted document" label and "Ask again" alert | |
| FM-30 | A step of Document deletion fails | Whole deletion rolled back | `backend/tests/failure_modes/test_fm30_document_deletion_rolled_back.py` |
| FM-31 | Per-IP rate limit exceeded | HTTP 429 with a clear message | `backend/tests/failure_modes/test_fm31_rate_limit_exceeded.py` |
| FM-32 | Gemini quota exhausted during a Question (chat model or query embedding) | Clear message: "The AI service quota is exhausted, try again later" (HTTP 503 `ai_quota_exhausted`, or the `error` of the streamed run's `failed` lifecycle event); nothing stored | `backend/tests/failure_modes/test_fm32_ai_quota_exhausted_during_a_question.py` |
| FM-33 | Streaming client disconnects and reconnects | Stream resumes from the replay buffer after the last sequence number the client saw: nothing missed, nothing twice | `backend/tests/failure_modes/test_fm33_stream_client_reconnects.py` |
| FM-34 | Published message is unroutable (missing queue) | Publisher raises an error; nothing is lost silently | `backend/tests/failure_modes/test_fm34_unroutable_message.py` |
| FM-35 | Database unreachable when the api checks its readiness | `/readyz` answers 503 `degraded` naming the database; `/healthz` stays 200 | `backend/tests/failure_modes/test_fm35_readyz_database_unavailable.py` |
| FM-36 | Fenced or indented code block | Rejected (unsupported Markdown): the splitter strips code indentation and reads `#` lines as headings | `backend/tests/failure_modes/test_fm36_code_block.py` |
| FM-37 | Table | Rejected (unsupported Markdown): a table cut between rows loses its header | `backend/tests/failure_modes/test_fm37_table.py` |
| FM-38 | HTML block or HTML comment (a block made only of a `<script>` goes through FM-08) | Rejected (unsupported Markdown): the splitter reads `#` lines inside it as headings | `backend/tests/failure_modes/test_fm38_html_block.py` |
| FM-39 | Setext heading (underlined with `===` or `---`) | Rejected (unsupported Markdown): the splitter does not see the heading | `backend/tests/failure_modes/test_fm39_underlined_heading.py` |
| FM-40 | Heading inside a block quote or a list | Rejected (unsupported Markdown): the splitter does not see the heading | `backend/tests/failure_modes/test_fm40_nested_heading.py` |
| FM-41 | Nested list, or list item with more than one block | Rejected (unsupported Markdown): the splitter flattens the list | `backend/tests/failure_modes/test_fm41_complex_list.py` |
| FM-42 | Link reference definition (`[id]: url`) | Rejected (unsupported Markdown): the definition ends up in a Chunk apart from the link | `backend/tests/failure_modes/test_fm42_link_reference_definition.py` |
| FM-43 | Character that is not printable: tab, no-break or ideographic space, zero-width joiner or non-joiner, control character | Rejected (unsupported Markdown), naming the character: the splitter removes it, joining words and breaking emoji sequences and Persian or Indic spelling | `backend/tests/failure_modes/test_fm43_removed_character.py` |
| FM-44 | Syntax outside CommonMark (footnotes, math, admonitions) | Read as plain text and indexed as written | `backend/tests/failure_modes/test_fm44_syntax_outside_commonmark.py` |
| FM-45 | Split that would lose, add or move text (a case no rule above foresees) | At upload: rejected (unsupported Markdown), naming the line where the text first differs. At ingestion: Document `failed` with the same explanation, no retry, nothing embedded | `backend/tests/failure_modes/test_fm45_split_would_change_the_text.py` |
| FM-46 | A Chunk's text is not an exact passage of the Document | Accepted limit: lines are stripped, blank lines dropped, blocks joined with a hard line break and trailing-space hard breaks lost; a Citation cannot point to the exact lines | `backend/tests/failure_modes/test_fm46_chunk_text_is_not_the_exact_passage.py` |
| FM-47 | Heading with inline Markdown or a closing `#` sequence | Accepted limit: the heading path holds the heading as written (``Using `frob` ##``) | `backend/tests/failure_modes/test_fm47_heading_path_keeps_markdown.py` |
| FM-48 | Headings above a Chunk | Accepted limit: they are in the heading path, not in the text that is embedded | `backend/tests/failure_modes/test_fm48_heading_not_in_chunk_text.py` |
| FM-49 | Paragraph longer than a Chunk, written on one line | Accepted limit: cut between words, possibly in the middle of a sentence | `backend/tests/failure_modes/test_fm49_long_paragraph_cut_mid_sentence.py` |
| FM-50 | File rejected for unsupported Markdown | Accepted limit: nothing is kept (a Replace keeps the old Document); once that Markdown is supported, the user uploads the file again | `backend/tests/failure_modes/test_fm50_rejected_file_not_kept.py` |
| FM-51 | Broker does not confirm a scheduled Job | Logged; the scheduler keeps running and the next slot publishes the Job again (`/readyz` reports it late after two intervals, FM-24) | `backend/tests/failure_modes/test_fm51_scheduler_cannot_publish.py` |
| FM-52 | Reconciliation fails before committing (for example a republish is not confirmed) | Whole Job rolled back, including its `job_runs` entry; dead letters go back to the DLQ; the message is requeued and the Job runs again | `backend/tests/failure_modes/test_fm52_reconciliation_fails.py` |
| FM-53 | Question empty, longer than 2,000 characters, or not sent as a human message | Refused with a message (`invalid_argument`); nothing started or stored | `backend/tests/failure_modes/test_fm53_invalid_question.py` |
| FM-54 | Answer takes longer than 180 seconds | Run fails: "The answer took too long. Please ask again."; nothing stored; the Conversation accepts the next Question | `backend/tests/failure_modes/test_fm54_answer_takes_too_long.py` |
| FM-55 | Question asked while another of the same Conversation is being answered | Refused: "A question is already being answered in this conversation. Wait for its answer, then ask again." (`not_supported`); the first Answer completes | `backend/tests/failure_modes/test_fm55_question_while_another_is_answered.py` |
| FM-56 | The api stops (or crashes) while answering | Run fails: "The service restarted before the answer was complete. Please ask again." — at shutdown, or when the api starts again after a crash; the Conversation is not blocked | `backend/tests/failure_modes/test_fm56_api_restarts_while_answering.py` |
