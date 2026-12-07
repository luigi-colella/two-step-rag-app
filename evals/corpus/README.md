# Evaluation corpus

The documents the evaluations index and ask questions about ([`docs/evals.md`](../../docs/evals.md), [ADR-0033](../../docs/adr/0033-evaluation-corpus-judge-and-runner.md)).

## `opensource-guide/`

Content based on [github.com/github/opensource.guide](https://github.com/github/opensource.guide) used under the [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) license. Copyright © Open Source Guides authors. The licence text is in [`opensource-guide/LICENSE`](opensource-guide/LICENSE).

Source: the 13 English articles in `_articles/` at commit [`e7ac98e94600c5eea834f9a026c000d26b28df24`](https://github.com/github/opensource.guide/tree/e7ac98e94600c5eea834f9a026c000d26b28df24/_articles) (2026-09-30), one file per article, with the same file names.

Changes made, so that every file is Markdown the app accepts ([ADR-0029](../../docs/adr/0029-langchain-markdown-splitting-and-unsupported-markdown.md)):

* Front matter reduced to `title` and `description`; the site's layout fields removed.
* HTML pull-quote asides (`<aside class="pquote">`, quotes of community members with their avatar) removed.
* HTML checklists (`<div>` with a checkbox and a label) turned into list items with the label's text.
* Images removed (they point to files of the original site).
* Nested list items joined into their parent item, separated by semicolons; list items with several paragraphs joined into one paragraph; one sentence in the accessibility article reworded after joining ("Write error messages that explain what happened, show how to fix it, and link to docs if needed.").
* A hair space (U+200A) replaced by a space; runs of blank lines reduced to one.

The text is otherwise unchanged, links included.
