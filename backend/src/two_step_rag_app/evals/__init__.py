"""Evaluation runs: answer and retrieval quality over a fixed corpus (ADR-0026, ADR-0033).

`python -m two_step_rag_app.evals` indexes the corpus in a throwaway database, asks every
question of the dataset through the RAG graph, scores each Answer with deterministic evaluators
and LLM judges, and writes a Markdown report with its data next to it.
"""
