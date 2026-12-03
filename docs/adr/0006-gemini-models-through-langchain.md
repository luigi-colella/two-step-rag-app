---
status: accepted
date: 2026-12-03
decision-makers: project maintainer
---

# Gemini models through LangChain

## Context and Problem Statement

The RAG pipeline needs a chat model (question rewriting and answer generation) and an embedding model (indexing and retrieval). The stack is built on the LangChain ecosystem. Which provider and integration do we use, and how do we keep the provider replaceable?

## Decision Drivers

* Native, maintained LangChain integration.
* A managed API: no GPU infrastructure to operate.
* The chat provider must be replaceable by configuration.
* Embedding model and dimensions must be identical in every environment, because vectors from different models or sizes are not comparable.
* Vectors must fit pgvector's index limits.

## Considered Options

* Gemini through `langchain-google-genai`
* Any provider through an OpenAI-compatible adapter (`ChatOpenAI` with `base_url`)
* Self-hosted open-weight models

## Decision Outcome

Chosen option: "Gemini through `langchain-google-genai`", because it is an official MIT-licensed LangChain integration for both chat and embeddings, and LangChain's `init_chat_model` already abstracts the chat provider.

* Chat: `init_chat_model("google_genai:<model>")`; the model string comes from configuration. Another LangChain-supported provider can be used by changing configuration and installing its integration package.
* Embeddings: `GoogleGenerativeAIEmbeddings` with `gemini-embedding-001` and `output_dimensionality=768`.
* Evaluation judges use a different model from the pipeline ([ADR-0020](0020-evaluations-with-langsmith-and-openevals.md)).

### Consequences

* Good, because 768 dimensions fit pgvector's HNSW index limit (2,000 dimensions for the `vector` type) and halve storage compared with 1,536 (roughly 3 GB instead of 6 GB of raw vectors per million chunks).
* Good, because `gemini-embedding-001` is trained to be truncated (Matryoshka representation), so reduced dimensions keep most of the quality.
* Bad, because changing the embedding model or its dimensions requires re-indexing every document.
* Bad, because document text and questions are sent to Google. Operators with confidential data must use a quota whose terms exclude using data to improve Google's products; see [`docs/deployment.md`](../deployment.md).
* Neutral, because Gemini rate limits apply per project; the worker retries on HTTP 429 ([ADR-0015](0015-messaging-with-rabbitmq-and-aio-pika.md)).

### Confirmation

Configuration tests assert the embedding model and dimensions; the database schema stores the dimensions.

## Pros and Cons of the Options

### OpenAI-compatible adapter

* Good, because one client reaches many providers.
* Bad, because `ChatOpenAI` targets the official OpenAI specification only and drops provider-specific fields; LangChain recommends provider packages for some providers.
* Bad, because it duplicates what `init_chat_model` already provides.

### Self-hosted open-weight models

* Good, because data never leaves the infrastructure.
* Bad, because good models need GPUs to run at acceptable latency.

## More Information

* `GoogleGenerativeAIEmbeddings`: https://reference.langchain.com/python/langchain-google-genai/embeddings/GoogleGenerativeAIEmbeddings
* LangChain Google embeddings: https://docs.langchain.com/oss/python/integrations/embeddings/google_generative_ai
* `gemini-embedding-001` dimensions: https://docs.cloud.google.com/vertex-ai/generative-ai/docs/embeddings/get-text-embeddings
* `ChatOpenAI` limits: https://docs.langchain.com/oss/python/integrations/chat/openai
* Gemini API terms (unpaid vs paid data use): https://ai.google.dev/gemini-api/terms
* pgvector index limits: https://github.com/pgvector/pgvector
