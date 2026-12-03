---
status: accepted
date: 2026-12-03
decision-makers: project maintainer
---

# Script removal at upload

## Context and Problem Statement

Markdown can contain raw HTML, including `<script>` elements. Executable content has no use in this product and is a risk if rendered. Documentation can also legitimately show `<script>` inside code blocks. How do we handle scripts in uploaded files?

## Decision Drivers

* Executable content never reaches storage.
* Documentation examples inside code blocks and inline code stay untouched.
* The user knows what is removed before it happens.
* Defence in depth in the document viewer.

## Considered Options

* Remove `<script>` elements at upload, after explicit user confirmation
* Remove them silently
* Reject files that contain scripts
* Store as-is and sanitize only when rendering

## Decision Outcome

Chosen option: "Remove `<script>` elements at upload, after explicit user confirmation", because the stored document stays clean and the user stays in control.

Flow:

1. The api parses the file with `markdown-it-py` (CommonMark) and finds `<script>` elements only in raw HTML tokens, not in code blocks or inline code. Matching is case-insensitive and includes attributes and self-closing forms.
2. If none are found, the upload proceeds.
3. Otherwise the file becomes a **Pending Upload** and nothing is indexed. The response asks for confirmation: "This file contains N `<script>` elements (lines …). They will be removed before upload. Continue?". An unclosed `<script>` extends to the end of the file under CommonMark rules, so the dialog states how many lines will be removed.
4. **Continue** stores only the sanitized text; the fingerprint is computed on it ([ADR-0012](0012-duplicate-detection-by-content-fingerprint.md)). **Cancel**, or no answer within one hour, discards the pending upload; the confirm endpoint rejects expired uploads and the scheduler purges them ([ADR-0016](0016-scheduler-and-idempotent-worker-jobs.md)).
5. The document viewer renders raw HTML as text, never as HTML, which also neutralises `onerror` attributes, `<iframe>` and `javascript:` links.

### Consequences

* Good, because the original content with scripts is never stored beyond the pending window.
* Good, because code examples are preserved.
* Bad, because uploading becomes a two-step interaction when scripts are present.

### Confirmation

Failure-mode tests: script in HTML vs in a code block, unclosed script, confirm after expiry, re-upload of the same file detected as duplicate after sanitization.

## Pros and Cons of the Options

### Silent removal

* Good, because uploads stay one step.
* Bad, because the stored document differs from the file without the user knowing.

### Reject files with scripts

* Good, because it is simplest.
* Bad, because the user must edit the file manually.

### Sanitize only at render

* Good, because the original is preserved.
* Bad, because unsafe content is stored and every consumer must remember to sanitize.

## More Information

* markdown-it-py: https://github.com/executablebooks/markdown-it-py
* CommonMark HTML blocks (a `<script>` block ends at `</script>` or at the end of the document): https://spec.commonmark.org/current/#html-blocks
