---
status: accepted
date: 2026-12-03
decision-makers: project maintainer
---

# English corpus and questions

## Context and Problem Statement

Retrieval quality depends on the embedding model, prompts and evaluation data matching the language of documents and questions. Which languages does the product support?

## Decision Drivers

* Retrieval and answer quality.
* The widest choice of models, evaluators and benchmarks.
* A single language for the evaluation dataset.

## Considered Options

* English documents and questions
* Multilingual documents and questions

## Decision Outcome

Chosen option: "English documents and questions", because it lets prompts, the evaluation dataset and evaluator prompts be tuned for one language.

### Consequences

* Good, because evaluation results are comparable across runs.
* Bad, because documents or questions in other languages may retrieve poorly; this is not tested.

### Confirmation

The evaluation dataset ([ADR-0020](0020-evaluations-with-langsmith-and-openevals.md)) is English only.

## Pros and Cons of the Options

### Multilingual documents and questions

* Good, because it serves more users.
* Bad, because it multiplies the evaluation effort and constrains model choice.
