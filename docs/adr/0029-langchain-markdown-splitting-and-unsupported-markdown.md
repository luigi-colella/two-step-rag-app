---
status: accepted
date: 2026-12-05
decision-makers: project maintainer
---

# LangChain Markdown splitting and rejection of unsupported Markdown

## Context and Problem Statement

[ADR-0010](0010-heading-aware-chunking.md) chose LangChain's `MarkdownHeaderTextSplitter`, followed by a size-limited splitter of our own that never cuts code blocks or tables. Implementing it showed that `MarkdownHeaderTextSplitter` (langchain-text-splitters 1.2) reads the text line by line and does not parse Markdown:

* It strips every line, inside code blocks too, drops blank lines and removes every character that is not printable (tabs, no-break spaces, zero-width joiners).
* Any line starting with `#` and a space is a heading, also inside an indented code block, an HTML comment or a fence it closed too early.
* Setext headings and headings inside block quotes or lists are not headings to it.

A false heading moves every following Chunk under a wrong heading path, up to the next real heading. Keeping code blocks and tables whole needs a Markdown parser of our own on top of the library. Which Markdown do we split, and how?

## Decision Drivers

* Library code over custom code.
* No silent damage: a Chunk never sits under a wrong heading, and no text is lost or altered beyond what is documented.
* A clear message to the user, naming what to change and where.
* Every limit is recorded in the failure-mode catalogue, so a later phase can lift it.

## Considered Options

* LangChain's splitters for the Markdown they handle; reject any other Markdown at upload
* Our own `TextSplitter` that parses the text with markdown-it-py and keeps code blocks and tables whole
* LangChain's `ExperimentalMarkdownSyntaxTextSplitter`, then a size-limited splitter
* Rewrite or remove unsupported elements at upload, with a preview the user approves

## Decision Outcome

Chosen option: "LangChain's splitters for the Markdown they handle; reject any other Markdown at upload", because it keeps the splitting to library code and turns every case the library gets wrong into a clear rejection instead of silent damage.

* **Splitting.** `MarkdownHeaderTextSplitter` (ATX headings 1 to 6, headings stripped from the text) splits the text into sections; `RecursiveCharacterTextSplitter` cuts sections longer than 1,500 characters, without overlap. A Chunk's metadata holds its heading path (`Installation › Requirements`), built from the headings the splitter records.
* **Supported Markdown.** The text without front matter is parsed with markdown-it-py (CommonMark, tables enabled). Supported: paragraphs, ATX headings outside block quotes and lists, block quotes, lists whose items hold one block at most, thematic breaks, and any inline Markdown. Syntax outside CommonMark (footnotes, math, admonitions) is read as the paragraph text it is. Everything else is unsupported: code blocks, tables, HTML blocks and comments, setext headings, headings inside block quotes or lists, nested lists, list items with several blocks, link reference definitions, and any character that is not printable but the line break. This is a list of what is allowed, so an element nobody thought of is refused too.
* **Check of the split.** After splitting, the Chunks must hold, in order, every character of the text that is neither whitespace nor part of a heading line. A split that would lose, add or move text is refused, naming the line where the text first differs. This catches what the list above did not foresee.
* **At upload.** The upload runs the same split, after the rules of [ADR-0003](0003-markdown-as-the-input-format.md) and the script removal of [ADR-0013](0013-script-removal-at-upload.md) and before the duplicate check. Unsupported Markdown rejects the file with code `unsupported_markdown` and a message that names each kind of element with its lines in the uploaded file, for example: "This file contains Markdown that is not supported yet: fenced code block (line 5), table (lines 12, 30). Remove or rewrite these parts and upload the file again." Nothing is kept: neither a Document nor a Pending Upload.
* **At ingestion.** The worker runs the same split. A Document it cannot split fails at once, without retry, with the same explanation; nothing is embedded.

This ADR supersedes ADR-0010.

### Consequences

* Good, because splitting is library code and our code only decides what to accept.
* Good, because no Chunk carries a wrong heading path, and the user learns at upload what to change.
* Bad, because many real documents are rejected, most of all technical ones with code blocks or tables.
* Bad, because a Chunk's text is not an exact passage of the Document (stripped lines, no blank lines, blocks joined with hard line breaks), so a Citation cannot point to the exact lines it quotes.
* Bad, because the headings are in the heading path, not in the text that is embedded, and a long one-line paragraph is cut in the middle of a sentence.
* Bad, because a rejected file is not kept: once its Markdown is supported, the user has to upload it again.

These limits are FM-36 to FM-50 in the [failure-mode catalogue](../failure-modes.md).

### Confirmation

Unit tests of the supported Markdown and of the split, and one failure-mode test per limit (FM-36 to FM-50).

## Pros and Cons of the Options

### LangChain's splitters, rejecting any other Markdown

* Good, because it is library code, with a short check of our own.
* Bad, because of the rejections and limits listed above.

### Our own `TextSplitter` over markdown-it-py

* Good, because a Chunk's text is an exact slice of the Document, code keeps its indentation and code blocks and tables are never cut.
* Bad, because the splitting rules are our code, about 200 lines to maintain.

### `ExperimentalMarkdownSyntaxTextSplitter`, then a size-limited splitter

* Good, because it keeps the original whitespace.
* Bad, because it separates every code block from the text that explains it, returns nothing for an unclosed fence, does not recognise setext headings and is marked experimental.

### Rewriting or removing unsupported elements, with a preview

* Good, because fewer files are rejected.
* Bad, because code cannot be rewritten without damage, approving many previews leads to approving without reading, and the original file would be lost.

## More Information

* `MarkdownHeaderTextSplitter`: `langchain_text_splitters/markdown.py` in langchain-text-splitters 1.2.0
* markdown-it-py: https://github.com/executablebooks/markdown-it-py
* CommonMark: https://spec.commonmark.org
