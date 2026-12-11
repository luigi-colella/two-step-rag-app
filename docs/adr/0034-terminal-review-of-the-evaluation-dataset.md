---
status: superseded by ADR-0035
date: 2026-12-07
decision-makers: project maintainer
---

# Terminal review of the evaluation dataset

## Context and Problem Statement

The evaluation questions and their reference answers are drafted by an LLM and must be reviewed by a person ([ADR-0026](0026-evaluations-reported-on-main.md)). Reading a YAML file beside 13 articles makes that review slow and error-prone: the reviewer has to find, for each answer, the passage that supports it. How does a reviewer check each question against its source, and how is the verdict recorded?

## Decision Drivers

* Review effort: the supporting passage is shown, not searched for.
* The dataset stays in the repository, as the single source of truth, and each verdict is visible in its diff.
* Few moving parts: no extra service for a task done a few times a year.
* Testability: the tool has the same tests and coverage as the rest of the backend.

## Considered Options

* Evidence quotes in the dataset and a terminal tool (Textual) that shows them highlighted in the sources
* The same evidence and a local web page
* Label Studio, with scripts to export the questions and import the verdicts
* LangSmith annotation queues
* Argilla

## Decision Outcome

Chosen option: "Evidence quotes in the dataset and a terminal tool (Textual)", because it puts question, reference answer, quotes and highlighted sources on one screen, writes verdicts straight into the dataset file and adds only a development dependency.

* Each answerable question lists `evidence`: passages of its sources quoted as plain text. A quote is matched ignoring whitespace, link targets, HTML tags and emphasis markers, so it can span a line break or a list item. Tests require evidence for every answerable question and fail when a quote is not in its sources.
* Each question has an optional `review`: `status` (`approved` or `rejected`) and an optional `note`.
* Evidence and reviews are not inputs of a run, so they do not change the dataset version.
* `python -m base_langchain_rag.evals.review` shows one question at a time and saves each verdict at once; the questions file has one canonical YAML form (`dump_questions`), so a save changes only the verdict's lines. Textual is a development dependency, like the rest of the evaluation tooling.

### Consequences

* Good, because the reviewer reads the supporting passage in context instead of searching for it, and a wrong quote is caught by a test.
* Good, because verdicts are in the repository, reviewed with the rest of the change.
* Good, because nothing runs besides the terminal.
* Bad, because the sources are shown as Markdown text, not rendered.
* Bad, because one person reviews at a time, from a clone of the repository.
* Bad, because the questions file is machine-written (folded long strings, fixed key order): hand edits are normalised by the next save.

### Confirmation

Unit tests of the evidence matcher, of the questions file's canonical form, and of the tool driven headless (Textual's pilot); the committed dataset passes the evidence checks.

## Pros and Cons of the Options

### Local web page

* Good, because Markdown can be rendered and the mouse used.
* Bad, because a server must be written and tested, and the project's UI rules (Cloudscape only) would apply or need an exception.

### Label Studio

* Good, because it is a mature labelling tool with a RAG review template and several reviewers.
* Bad, because it is one more service to run, and two conversion scripts keep the data in two places during a review.

### LangSmith annotation queues

* Good, because LangSmith is already used, with nothing to install.
* Bad, because queues review runs, not dataset examples, do not highlight passages in a source, and verdicts must be copied back to the repository.

### Argilla

* Good, because it has question, answer and context fields with review forms.
* Bad, because it needs a server and a search engine, its maintenance has slowed, and its hosted option lost stored data in 2026.

## More Information

* Textual: https://textual.textualize.io
* Label Studio RAG review template: https://labelstud.io/templates/llm_rag_human_feedback
* LangSmith annotation queues: https://docs.langchain.com/langsmith/annotation-queues
* Databricks recommends reviewing expected facts rather than whole answers: https://docs.databricks.com/aws/en/agents/agent-evaluation/review-app
