---
status: accepted
date: 2026-12-05
decision-makers: project maintainer
---

# Retrieval cutoff on similarity or keyword match

## Context and Problem Statement

[ADR-0008](0008-deterministic-answer-reliability-signals.md) answers "Not found" when no retrieved Chunk passes the retrieval cutoff, without defining the cutoff. Retrieval is hybrid ([ADR-0009](0009-pgvectorstore-hybrid-search-and-indexing.md)): `PGVectorStore` runs a vector search and a full-text search and fuses the two rankings. A search always returns its nearest Chunks, relevant or not, and the fused score of reciprocal rank fusion depends only on a Chunk's rank in each list (`1/(60 + rank)`): the first Chunk of an unrelated question scores the same as the first Chunk of a relevant one. Which signal decides that a Chunk is relevant enough to reach the model?

## Decision Drivers

* An unrelated question must end as "Not found" without an LLM call (cost, latency, quota).
* Exact matches of names, codes and identifiers, the reason for hybrid search, must not be lost.
* The cutoff is deterministic and testable with fake embeddings.
* Library code over custom code where a maintained component exists.
* The threshold depends on the embedding model and must be tunable without a code change.

## Considered Options

* Cosine similarity at or above a minimum, or a full-text match, applied before the fusion
* Cosine similarity at or above a minimum, for every Chunk
* No score cutoff: the top Chunks always reach the model, which abstains when they do not answer
* LangChain's `similarity_score_threshold` retriever
* An LLM grader of the retrieved Chunks (LangGraph's agentic RAG tutorial)

## Decision Outcome

Chosen option: "Cosine similarity at or above a minimum, or a full-text match, applied before the fusion", because it removes unrelated questions before any LLM call and keeps keyword-only matches.

* The fusion function of `HybridSearchConfig` (an extension point of langchain-postgres) drops the vector results whose cosine similarity is below `RETRIEVAL_MIN_SIMILARITY` (default 0.60), keeps every full-text result (a Chunk that contains every word of the query, `plainto_tsquery`), and fuses the rest with the library's `reciprocal_rank_fusion`.
* Each search takes 20 candidates from each side; at most `RETRIEVAL_TOP_K` Chunks (default 6) reach the model. Only Chunks of `indexed` Documents are kept.
* A Question whose Chunks pass the cutoff but do not answer it is caught by the model's Abstention: the answer prompt asks for exactly "Not found in your documents." when the sources lack the answer.
* The default comes from a measurement with `gemini-embedding-001` at 768 dimensions on sample passages: questions the text answered scored 0.68 to 0.84, unrelated questions 0.42 to 0.55, and questions on the same topic that the text did not answer 0.70 to 0.73. The evaluation suite ([ADR-0026](0026-evaluations-reported-on-main.md)) re-checks it with its unanswerable questions.
* Each search builds its own `HybridSearchConfig`: `PGVectorStore` writes the query into the configuration it receives, so a shared one would keep the first question's full-text query.

### Consequences

* Good, because an unrelated question costs one query embedding and no chat-model call.
* Good, because a Chunk containing every word of a short, specific question passes even when its embedding is not close.
* Bad, because the full-text side requires every word of the query, so long natural-language questions rarely match on keywords alone; for them the cutoff is the similarity alone.
* Bad, because a short question made of common words can match a Chunk on keywords alone; the model's Abstention and citation validation remain as safeguards.
* Bad, because the threshold must be measured again if the embedding model changes.

### Confirmation

Tests with deterministic fake embeddings (equal texts have similarity 1, others near 0) cover a Chunk passing on similarity alone, on keywords alone, an unrelated question retrieving nothing, Chunks of Documents not `indexed`, the top-k limit, and separate full-text queries per search (FM-25). The evaluation suite reports correct abstention.

## Pros and Cons of the Options

### Cosine similarity for every Chunk

* Good, because one signal with one threshold is simple to reason about.
* Bad, because exact codes and names, whose embeddings are blurred, fail the threshold although the text contains them.

### No score cutoff

* Good, because nothing relevant is ever dropped.
* Bad, because every unrelated question costs a chat-model call and depends on the model abstaining.

### `similarity_score_threshold`

* Good, because it is LangChain's standard retriever option.
* Bad, because with hybrid search `PGVectorStore` reports the fused score as the distance: the relevance score `1 - score` is about 0.97 for every Chunk under reciprocal rank fusion, and inverted under the weighted sum, so the threshold filters nothing.

### LLM grader

* Good, because it judges relevance semantically.
* Bad, because it adds an LLM call per question, beyond the two that [ADR-0007](0007-two-step-rag-with-langgraph.md) allows, and is not deterministic.

## More Information

* Hybrid search configuration and fusion functions: https://github.com/langchain-ai/langchain-postgres/blob/HEAD/langchain_postgres/v2/hybrid_search_config.py
* LangChain retrieval patterns: https://docs.langchain.com/oss/python/deepagents/retrieval
* LangGraph agentic RAG (document grading): https://docs.langchain.com/oss/python/langgraph/agentic-rag
* PostgreSQL `plainto_tsquery`: https://www.postgresql.org/docs/17/textsearch-controls.html
