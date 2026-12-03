---
status: accepted
date: 2026-12-03
decision-makers: project maintainer
---

# Duplicate detection by content fingerprint

## Context and Problem Statement

The same document uploaded twice duplicates chunks and skews retrieval. The same file saved by different editors can differ only in BOM, line endings or trailing whitespace. How do we detect duplicates?

## Decision Drivers

* Detect the same content regardless of file name, BOM, line endings and trailing whitespace.
* Exact, deterministic, explainable to the user.
* Race-free when two identical uploads arrive at once.
* Prefer maintained standard components over custom ones.

## Considered Options

* Python standard library: normalize, then SHA-256 (`hashlib`, `unicodedata`)
* Faster or non-cryptographic hashes (`blake3`, `xxhash`)
* Storage- or database-side hashing (S3/R2 checksums, Postgres `sha256()`)
* Near-duplicate detection (MinHash with `datasketch`, TLSH, SimHash)

## Decision Outcome

Chosen option: "Python standard library: normalize, then SHA-256", because no library or service performs this normalization and hashing in one step, and every surveyed project computes fingerprints with `hashlib` plus a few lines of its own.

Fingerprint, computed on the sanitized text ([ADR-0013](0013-script-removal-at-upload.md)):

1. Decode as strict UTF-8.
2. Remove a leading BOM.
3. Replace `\r\n` with `\n`.
4. Strip spaces and tabs at the end of every line.
5. Apply Unicode NFC normalization.
6. SHA-256 of the UTF-8 bytes.

The fingerprint is stored in a `UNIQUE` column with a `fingerprint_version`; a unique-constraint violation means "duplicate" and the upload is rejected with "Same content as *X*, uploaded on *date*". Deleting a document frees its fingerprint.

### Consequences

* Good, because the function is pure and trivially covered by tests.
* Good, because the database constraint handles concurrent identical uploads.
* Good, because `fingerprint_version` allows changing the rules and recomputing later.
* Bad, because near-duplicates (a small edit) are not detected.

### Confirmation

Unit tests for each normalization step (CRLF, BOM, trailing whitespace, NFC variants) and an integration test for concurrent uploads.

## Pros and Cons of the Options

### blake3 / xxhash

* Good, because they are faster.
* Bad, because speed is irrelevant for files up to 5 MB, and xxhash is not collision-resistant.

### Storage- or database-side hashing

* Bad, because S3, R2 and SeaweedFS checksums hash raw bytes after upload, and S3 ETags are not reliable MD5s.
* Bad, because Postgres can express the normalization in SQL but ties results to the server's encoding and Unicode version.

### Near-duplicate detection

* Good, because it catches edited copies.
* Bad, because it is probabilistic, needs tuned thresholds and cannot back a unique constraint.

## More Information

* `hashlib.file_digest`: https://docs.python.org/3/library/hashlib.html
* `unicodedata`: https://docs.python.org/3/library/unicodedata.html
* S3 checksums: https://docs.aws.amazon.com/AmazonS3/latest/userguide/checking-object-integrity-upload.html
* DVC 3 dropped line-ending normalization: https://doc.dvc.org/user-guide/upgrade
* Open WebUI hashes extracted text (no normalization): https://github.com/open-webui/open-webui/blob/main/backend/open_webui/routers/retrieval.py
* datasketch: https://github.com/ekzhu/datasketch
