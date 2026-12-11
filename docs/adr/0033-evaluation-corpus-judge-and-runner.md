---
status: superseded by ADR-0035
date: 2026-12-07
decision-makers: project maintainer
---

# Evaluation corpus, judge model and runner

## Context and Problem Statement

[ADR-0026](0026-evaluations-reported-on-main.md) decided how evaluations run and reach `main`, but left open which public corpus to use, which model judges the Answers, and how the suite is executed. The corpus must be English Markdown with a permissive licence ([ADR-0004](0004-english-corpus-and-questions.md)) and must pass the upload checks, which reject code blocks, tables, HTML and nested lists ([ADR-0029](0029-langchain-markdown-splitting-and-unsupported-markdown.md)). The judge must differ from the pipeline's model. Which corpus, which judge, and which runner?

## Decision Drivers

* Licensing: the corpus is committed to a public repository.
* Fidelity: the corpus goes through the same upload, splitting and indexing as a user's file.
* Judge quality: a judge that grades its own model's Answers tends to favour them; a stronger judge notices subtler errors.
* Operability: one provider credential, runs that fit the provider's request quotas.
* Testability: the runner has the same deterministic tests and coverage as the rest of the backend.

## Considered Options

* Corpus: Open Source Guides, adapted; a mix of heterogeneous collections (Open Source Guides, Microsoft's fictional Contoso / Northwind Health sample documents, Kubernetes concept pages, 18F guides)
* Judge: a larger model of the pipeline's provider; a model of another provider
* Runner: `langsmith.aevaluate` in a backend module; a pytest suite with `@pytest.mark.langsmith`

## Decision Outcome

**Corpus: Open Source Guides, adapted** (maintainer's choice). The 13 English articles of [github/opensource.guide](https://github.com/github/opensource.guide), CC BY 4.0, about 34,000 words of prose on running open source projects, committed under `evals/corpus/opensource-guide/` with the licence and a README stating the source commit and every change: Jekyll front matter reduced to `title` and `description`, HTML pull-quote asides and images removed, HTML checklists turned into lists, nested list items and multi-paragraph items joined into their parent item, one hair space replaced. The heterogeneous mix was set aside to keep the dataset small and reviewable; it can be added later as a new dataset version.

**Judge: `google_genai:gemini-3.5-flash`**, configurable with `EVAL_JUDGE_MODEL`, which must differ from `CHAT_MODEL`. A larger model of the same generation than the pipeline's default (`gemini-3.5-flash-lite`), using the same credential. A judge of another provider is the stronger guard against shared biases; it needs only a new value of `EVAL_JUDGE_MODEL` and the provider's package and key.

**Runner: `langsmith.aevaluate` in `base_langchain_rag.evals`** (`python -m base_langchain_rag.evals`), which ADR-0026 allows as an alternative to the pytest suite:

* PostgreSQL with pgvector starts in a throwaway container (testcontainers) and is migrated to the latest revision; the corpus is uploaded through the Library and indexed with the worker's indexer, then each question is the first Question of a new Conversation, answered by the RAG graph.
* Evaluators: deterministic (correct abstention, citation validity, retrieval hit, expected source cited, answer in English) and openevals judges (correctness, groundedness, helpfulness, retrieval relevance). A metric that does not apply to an Answer (groundedness of an Abstention) is skipped, not failed.
* Questions run one at a time; each chat model is throttled (`EVAL_REQUESTS_PER_MINUTE`) and embedding texts too (`EVAL_EMBEDDINGS_PER_MINUTE`), because the embedding API counts each text as a request.
* With `LANGSMITH_API_KEY` the dataset is created in LangSmith under a name holding the dataset version (a hash of corpus and questions) and the run is an experiment; without it, the same examples are evaluated locally, with tracing off.
* A run where any question has no Answer or any evaluator failed writes no report and exits with status 1.
* The report is `docs/evals/reports/YYYY-MM-DD-<short-sha>.md`, with a `.json` file of every score beside it; changes are computed against the latest earlier report of the same dataset version.

### Consequences

* Good, because the corpus is licensed for redistribution with attribution, and its adaptations are listed.
* Good, because the evaluation measures the same upload, retrieval and graph code that the api runs.
* Good, because one credential runs everything, and the runner is covered by unit tests with fake models.
* Bad, because the corpus covers one domain and one writing style; retrieval over very different documents is not measured.
* Bad, because a same-provider judge may share blind spots with the pipeline's model.
* Bad, because a run on free-tier quotas takes tens of minutes.

### Confirmation

Unit tests of the dataset loader (including the committed dataset and corpus), the evaluators, the report and the runner; the first run of the `evals.yml` workflow (ADR-0026).

## Pros and Cons of the Options

### Heterogeneous mix of collections

* Good, because retrieval faces different domains, styles and distractors.
* Bad, because every collection needs its own conversion (the sample documents are PDFs, Kubernetes pages are full of code blocks and shortcodes) and more questions to review.

### Judge of another provider

* Good, because it avoids biases shared by models of one family.
* Bad, because it needs a second provider account, credential and package.

### pytest suite with `@pytest.mark.langsmith`

* Good, because LangSmith syncs the dataset from the tests.
* Bad, because aggregating results into one report and linking the experiment rely on the plugin's internals, and an evaluation would run inside the unit-test tooling.
