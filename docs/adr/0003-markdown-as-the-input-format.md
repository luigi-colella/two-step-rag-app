---
status: accepted
date: 2026-12-03
decision-makers: project maintainer
---

# Markdown as the input format

## Context and Problem Statement

Users upload documents that the system indexes and answers questions about. Which files do we accept, and how strictly do we validate them?

## Decision Drivers

* A single input format keeps the ingestion pipeline small and fully testable.
* Markdown keeps its structure (headings, lists, tables, code) without lossy conversion, which improves chunking and citations.
* Invalid input must be rejected with a message the user can act on.

## Considered Options

* Accept Markdown files only, with strict validation
* Accept any text-like file and sniff its content

## Decision Outcome

Chosen option: "Accept Markdown files only, with strict validation", because the uploaded file is the document itself: what the user sees in the document view is exactly what is indexed and cited.

Validation rules, checked in this order, each with its rejection message:

| Rule | Message |
|---|---|
| Extension is `.md` or `.markdown` (case-insensitive) | "Not a Markdown file" |
| Size ≤ 5 MB | "File exceeds 5 MB" |
| Not empty (after removing a BOM and whitespace) | "File is empty" |
| No NUL bytes | "File contains binary data" |
| Decodes as strict UTF-8 (a UTF-8 BOM is allowed) | "File is not UTF-8 encoded" |

### Consequences

* Good, because there is no conversion step that could lose content or structure.
* Good, because every rule maps to one failure-mode test.
* Bad, because users must convert other formats to Markdown before uploading.

### Confirmation

Unit tests for every rule and message, listed in [`docs/failure-modes.md`](../failure-modes.md).

## Pros and Cons of the Options

### Accept Markdown files only, with strict validation

* Good, because behaviour is predictable and easy to explain.
* Bad, because a valid Markdown file with a wrong extension is rejected.

### Accept any text-like file and sniff its content

* Good, because it is more permissive.
* Bad, because content sniffing is heuristic and produces surprising results.
