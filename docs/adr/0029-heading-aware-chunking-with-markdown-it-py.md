---
status: proposed
date: 2026-12-05
decision-makers: project maintainer
---

# Heading-aware chunking with markdown-it-py

## Context and Problem Statement

[ADR-0010](0010-heading-aware-chunking.md) chose LangChain's `MarkdownHeaderTextSplitter` followed by a size-limited splitter that keeps code blocks and tables whole. Implementing it showed that `MarkdownHeaderTextSplitter` (langchain-text-splitters 1.2) does not keep the text it splits: it strips the whitespace of every line, including the lines inside fenced code blocks, removes non-printable characters such as tabs, and drops blank lines. Code loses its indentation, paragraphs lose the blank lines that separate them (so the next splitter can no longer split between paragraphs), setext headings are not recognised, and the stored text no longer matches the Document, so a Citation cannot point to the lines it quotes. `ExperimentalMarkdownSyntaxTextSplitter` keeps the whitespace but cuts every code block out of its section into a separate chunk and loses the content of an unclosed fence. How do we split Markdown into Chunks?

## Decision Drivers

* The drivers of ADR-0010: Chunks follow the document's sections, code blocks and tables are never cut, citations can show where a Chunk comes from.
* A Chunk's text is exactly the text of the Document, so code keeps its indentation and the document view can highlight the cited lines.
* Markdown is parsed as Markdown (CommonMark), not line by line.
* Library code over custom code where it does the job.

## Considered Options

* LangChain's `MarkdownHeaderTextSplitter`, then a size-limited splitter (ADR-0010)
* LangChain's `ExperimentalMarkdownSyntaxTextSplitter`, then a size-limited splitter
* Our own LangChain `TextSplitter` that parses the document with markdown-it-py

## Decision Outcome

Chosen option: "Our own LangChain `TextSplitter` that parses the document with markdown-it-py", because it is the only option that keeps the text exact while following headings and never cutting code or tables. markdown-it-py is already a dependency (script removal, [ADR-0013](0013-script-removal-at-upload.md)) and gives every block its source lines.

* The text is parsed with markdown-it-py's CommonMark preset with tables enabled. Every heading (ATX or setext) starts a section; a Chunk never spans two sections.
* Inside a section, consecutive top-level blocks are merged while the Chunk stays within the size limit (1,500 characters, no overlap). A Chunk is an exact slice of the source lines.
* Fenced and indented code blocks, tables and raw HTML blocks are never cut: an oversized one becomes a Chunk of its own. An oversized list or block quote is split between its items, an oversized paragraph between its lines, and only a single line longer than the limit is cut inside the line (by LangChain's `RecursiveCharacterTextSplitter`).
* Each Chunk's metadata holds its heading path (`Installation › Requirements`) and its first and last line in the Document's text.
* A heading with no content of its own makes no Chunk: it is part of the heading path of the Chunks below it.
* The splitter extends LangChain's `TextSplitter`, so it plugs into LangChain's documents and indexing API ([ADR-0009](0009-pgvectorstore-hybrid-search-and-indexing.md)).

This ADR supersedes ADR-0010 once accepted.

### Consequences

* Good, because code keeps its indentation and Citations can open the Document at the cited lines.
* Good, because headings, code blocks and tables are recognised as CommonMark defines them, for example a `#` line inside a fenced block is not a heading.
* Bad, because the splitting rules are our code; unit tests with Markdown fixtures cover them.
* Bad, as in ADR-0010, because a very large code block or table produces a Chunk above the size limit.

### Confirmation

Unit tests with Markdown fixtures: nested ATX and setext headings, `#` lines in code, indentation kept, oversized code blocks and tables, oversized lists, block quotes and paragraphs, very long lines, heading-only sections, metadata.

## Pros and Cons of the Options

### `MarkdownHeaderTextSplitter`, then a size-limited splitter

* Good, because it is the documented LangChain splitter for Markdown headings.
* Bad, because it strips every line (code indentation included), removes tabs and drops blank lines, so stored Chunks differ from the Document.
* Bad, because it recognises only ATX headings.

### `ExperimentalMarkdownSyntaxTextSplitter`, then a size-limited splitter

* Good, because it keeps the original whitespace.
* Bad, because it separates every code block from the text that explains it, and returns nothing for an unclosed fence.
* Bad, because it is marked experimental and subject to change.

## More Information

* `MarkdownHeaderTextSplitter` and `ExperimentalMarkdownSyntaxTextSplitter`: `langchain_text_splitters/markdown.py` in langchain-text-splitters 1.2.0
* markdown-it-py: https://github.com/executablebooks/markdown-it-py
* CommonMark: https://spec.commonmark.org
