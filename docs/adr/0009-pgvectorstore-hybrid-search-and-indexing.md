---
status: accepted
date: 2026-12-03
decision-makers: project maintainer
---

# PGVectorStore hybrid search and LangChain indexing

## Context and Problem Statement

Retrieval must combine semantic similarity with exact keyword matches (names, codes, identifiers in documentation), and the index must stay consistent when documents are replaced or deleted. Which store and indexing mechanism do we use?

## Decision Drivers

* Hybrid search (vector + full-text) for retrieval quality.
* One datastore for metadata, text and vectors: fewer services and transactional consistency.
* Library code over custom code where a maintained LangChain component exists.
* Re-indexing a document must never leave duplicate or orphan chunks.

## Considered Options

* `langchain-postgres` `PGVectorStore` with `HybridSearchConfig`, plus `index()` and `SQLRecordManager`
* Custom SQL hybrid search on pgvector (reciprocal rank fusion written by hand)
* A dedicated vector database (Qdrant, Milvus)

## Decision Outcome

Chosen option: "`PGVectorStore` with `HybridSearchConfig`, plus `index()` and `SQLRecordManager`", because it provides vector search fused with Postgres full-text search via reciprocal rank fusion (RRF) inside the Postgres we already run, and LangChain's indexing API replaces a document's chunks atomically from the record manager's point of view.

* Postgres 17 with pgvector (`pgvector/pgvector:pg17` image), HNSW index, 768-dimension vectors ([ADR-0006](0006-gemini-models-through-langchain.md)).
* `index(..., cleanup="incremental")` with `SQLRecordManager` on the same Postgres; the source id is the document id.
* Deleting a document removes its chunks in the same transaction as the document row ([ADR-0011](0011-document-lifecycle.md)).

### Consequences

* Good, because re-ingesting a document (retry, redelivery) is idempotent.
* Good, because backups, migrations and tests involve a single database.
* Bad, because `langchain-postgres` is still versioned 0.0.x and the older `PGVector` class is deprecated; we pin versions and cover the integration with tests against a real Postgres.
* Bad, because the documentation of hybrid search parameters (tsvector column, fusion weights) is thin; an early spike confirms the setup.

### Confirmation

Integration tests with testcontainers (Postgres + pgvector) cover hybrid retrieval, re-indexing and deletion.

## Pros and Cons of the Options

### Custom SQL hybrid search

* Good, because it gives full control (Microsoft's `rag-postgres-openai-python` shows the pattern).
* Bad, because it is code we must write, test and maintain.

### Dedicated vector database

* Good, because it scales to very large corpora.
* Bad, because it adds a service and splits data across two stores.

## More Information

* PGVectorStore: https://docs.langchain.com/oss/python/integrations/vectorstores/pgvectorstore
* Hybrid search config: https://github.com/langchain-ai/langchain-postgres/blob/HEAD/langchain_postgres/v2/hybrid_search_config.py
* SQLRecordManager: https://reference.langchain.com/python/langchain-classic/indexes/_sql_record_manager/SQLRecordManager
* Reference hybrid SQL: https://github.com/Azure-Samples/rag-postgres-openai-python
