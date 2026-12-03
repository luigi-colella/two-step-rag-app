---
status: accepted
date: 2026-12-03
decision-makers: project maintainer
---

# YAML front matter handling

## Context and Problem Statement

Many Markdown files start with a YAML front matter block (`---` … `---`) holding a title, tags or other metadata. Should it be indexed, and how is it used?

## Decision Drivers

* Metadata noise should not pollute retrieval.
* A meaningful title helps users recognise documents.
* A malformed block must not block the upload.

## Considered Options

* Exclude front matter from the index, use its `title`, show it on the document page
* Index front matter as regular text

## Decision Outcome

Chosen option: "Exclude front matter from the index, use its `title`, show it on the document page", because metadata keys and values rarely answer questions but often match queries spuriously.

* A valid YAML block at the very start of the file is parsed and stored separately from the indexed text.
* If it has a string `title`, that is the document's display title; otherwise the file name is.
* The document page shows the front matter.
* Invalid YAML is treated as ordinary text: it stays in the indexed content and the upload proceeds.

### Consequences

* Good, because document lists show human-friendly titles.
* Bad, because questions about front-matter values (for example tags) cannot be answered.

### Confirmation

Unit tests: valid block with and without `title`, invalid YAML, `---` not at the start of the file.
