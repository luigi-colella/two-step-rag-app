---
status: accepted
date: 2026-12-09
decision-makers: project maintainer
---

# Evaluations in LangSmith on traced runs

## Context and Problem Statement

[ADR-0026](0026-evaluations-reported-on-main.md), [ADR-0033](0033-evaluation-corpus-judge-and-runner.md) and [ADR-0034](0034-terminal-review-of-the-evaluation-dataset.md) built an evaluation suite into the repository: a public corpus, about 50 reviewed questions, a runner with LLM judges, and a manual workflow that commits a report to `main` with a personal access token. Before its first run, three problems became clear:

* The scores describe the app on that corpus only. Retrieval settings such as the similarity cutoff ([ADR-0030](0030-retrieval-cutoff-on-similarity-or-keyword-match.md)) depend on the corpus, so a deployment on other documents learns little from them.
* With about 50 questions and a non-deterministic judge, one question that changes outcome moves a metric by two points: deltas between reports are mostly noise unless runs are repeated.
* Committing reports from a workflow needs a long-lived personal token in a job that also runs the code being evaluated.

A survey of 41 open-source RAG applications found none whose workflow commits evaluation results to the repository; 27 publish no quality results at all, and several removed automated evaluations from CI. How should the app's answer quality be evaluated?

## Decision Drivers

* Quality must be measured on the documents and questions of the deployment being judged.
* No credential or workflow whose only purpose is publishing scores.
* Little code to maintain: the quality gate keeps 100% coverage of whatever is committed.
* Tracing to LangSmith already exists ([ADR-0019](0019-observability-with-langsmith.md)).

## Considered Options

* Keep the suite and its workflow, with a personal token, a GitHub App token, or `GITHUB_TOKEN` plus a dispatched CI run
* Keep the runner, corpus and dataset for local development only, without the workflow
* Remove the suite; evaluate in LangSmith on the app's traced runs

## Decision Outcome

Chosen option: "Remove the suite; evaluate in LangSmith on the app's traced runs", because it measures the deployment's own documents and questions, needs no publishing credential, and adds almost no code.

* The corpus, the dataset, the runner, the review tool, the `evals.yml` workflow and the report folder are removed; they remain in the repository's history.
* With `LANGSMITH_TRACING` on, every graph run carries the metadata `thread_id` (the Conversation's id), `question_id` and `answer_id`, so LangSmith groups the traces of a Conversation into a thread and each trace leads to the stored messages.
* Developers and operators evaluate in LangSmith: datasets built from traces, online LLM-as-judge evaluators on the `generate` runs, annotation queues for human review, and one tracing project per configuration to compare. [`docs/evals.md`](../evals.md) describes the workflow.
* Supersedes ADR-0026, ADR-0033 and ADR-0034.

### Consequences

* Good, because scores come from the deployment's own documents and questions, where corpus-dependent settings are tuned.
* Good, because no personal token, publishing workflow or judge rate limits remain in the repository.
* Bad, because no regression signal or score history comes with the repository: a change of prompt, model or retrieval setting is checked only by whoever evaluates it in LangSmith.
* Bad, because evaluating needs a LangSmith account, and traces with document text and questions leave the deployment ([ADR-0019](0019-observability-with-langsmith.md)).
* Neutral, because [ADR-0004](0004-english-corpus-and-questions.md) stays in force although its confirmation named the evaluation dataset; earlier ADRs that mention the suite are kept as written.

### Confirmation

A test checks that a traced run of a Question carries `thread_id`, `question_id` and `answer_id` on the graph run and its steps.

## Pros and Cons of the Options

### Keep the suite and its workflow

* Good, because a fixed corpus gives a comparable signal when the pipeline's code changes.
* Bad, because the scores describe one public corpus, are noisy at this size, and publishing them needs a write credential and a hardened workflow.

### Keep the runner, corpus and dataset for local development only

* Good, because a developer can still compare two versions of the pipeline on the same questions.
* Bad, because about 1,900 lines of code, 1,500 lines of tests and two dev dependencies are maintained for a signal that does not transfer to other documents.

### Remove the suite; evaluate in LangSmith on traced runs

* Good, because it reuses the existing tracing and measures real Questions.
* Bad, because the evaluation depends on a hosted service and on each team setting up its own evaluators.

## More Information

* LangSmith threads: https://docs.langchain.com/langsmith/threads
* LangSmith online evaluators: https://docs.langchain.com/langsmith/online-evaluations
* LangSmith annotation queues: https://docs.langchain.com/langsmith/annotation-queues
