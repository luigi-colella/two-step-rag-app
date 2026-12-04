# Evaluations

> Status: outline, completed as the corresponding features land.

How answer and retrieval quality is measured: [ADR-0026](adr/0026-evaluations-reported-on-main.md).

## Sections to complete

- Corpus: source, licence, location (`evals/corpus/`).
- Dataset: how questions and reference answers were generated and reviewed; unanswerable questions.
- Evaluators: openevals judges and deterministic evaluators, what each score means.
- Running locally.
- Running the `evals.yml` workflow (manual trigger, inputs, required secrets) and reading the report it commits to `main`.
- Reports: [`docs/evals/reports/`](evals/reports/).
