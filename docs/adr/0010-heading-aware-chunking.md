---
status: superseded by ADR-0029
date: 2026-12-03
decision-makers: project maintainer
---

# Heading-aware chunking

## Context and Problem Statement

Documents are split into chunks for retrieval. Splits that ignore structure separate a sentence from its section, or cut code blocks and tables in half, which hurts retrieval and makes citations hard to read. How do we split Markdown?

## Decision Drivers

* Chunks follow the document's sections.
* Code blocks and tables are never cut.
* Citations can show where a chunk comes from.

## Considered Options

* `MarkdownHeaderTextSplitter` followed by a size-limited splitter that keeps code blocks and tables whole
* `RecursiveCharacterTextSplitter` (optionally with Markdown separators) only

## Decision Outcome

Chosen option: "`MarkdownHeaderTextSplitter` followed by a size-limited splitter that keeps code blocks and tables whole", because it keeps each chunk inside one section and lets every chunk carry its heading path.

* Split by headings first; each chunk's metadata holds the heading path (for example `Installation › Requirements`).
* Sections longer than the size limit are split by paragraphs.
* Our splitter extends LangChain's text splitter and never splits inside a fenced code block or a table; an oversized block becomes its own chunk.
* YAML front matter is removed before splitting ([ADR-0014](0014-yaml-front-matter-handling.md)).

### Consequences

* Good, because citations show the heading path and open the document at the passage.
* Bad, because a very large code block or table produces a chunk above the size limit.

### Confirmation

Unit tests with Markdown fixtures (nested headings, fenced code, tables, front matter).

## Pros and Cons of the Options

### Recursive character splitter only

* Good, because it is the standard LangChain splitter.
* Bad, because neither variant guarantees that code blocks and tables stay whole, and headings are not kept as metadata.

## More Information

* Markdown header splitter: https://docs.langchain.com/oss/python/integrations/splitters/markdown_header_metadata_splitter
