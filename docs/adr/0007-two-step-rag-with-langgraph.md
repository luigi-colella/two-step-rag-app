---
status: accepted
date: 2026-12-03
decision-makers: project maintainer
---

# Two-step RAG with LangGraph

## Context and Problem Statement

Users ask questions about their documents, often as follow-ups in a conversation. How is the answer pipeline structured, and where does conversation state live?

## Decision Drivers

* Predictable latency and cost: a known, capped number of LLM calls per question.
* Control over each step, so citations and answer status can be enforced deterministically.
* Follow-up questions ("and for 2024?") must work.
* Traces that show each step separately.
* Conversations are domain data (citations, deleted-document markers) and belong in our own schema.

## Considered Options

* Two-step RAG as a LangGraph `StateGraph` with a rewrite step
* Agentic RAG (`create_agent` with a retrieval tool)
* Hybrid RAG (retrieval and answer validation loops)
* Deep Agents
* A plain LCEL chain

## Decision Outcome

Chosen option: "Two-step RAG as a LangGraph `StateGraph` with a rewrite step", because LangChain describes two-step RAG as the high-control, predictable-latency pattern for documentation Q&A, and LangGraph gives one traced node per step.

Graph: `rewrite` → `retrieve` → `generate`.

* `rewrite` runs only for follow-up turns. It turns the question and recent history into a standalone query. Its output is not streamed to the user (`nostream` tag).
* `retrieve` runs hybrid search ([ADR-0009](0009-pgvectorstore-hybrid-search-and-indexing.md)) and applies the retrieval cutoff ([ADR-0008](0008-deterministic-answer-reliability-signals.md)).
* `generate` writes the answer with `[n]` citations. The prompt treats retrieved content as data, never as instructions.
* At most two LLM calls per question.
* Conversations, messages and citations are stored in our Postgres tables, not in a LangGraph checkpointer.

### Consequences

* Good, because every question follows the same path, which makes behaviour testable with fake models.
* Good, because the graph can later gain validation nodes without restructuring.
* Bad, because the system cannot decide to search several times for complex questions.

### Confirmation

Unit tests run the graph with `GenericFakeChatModel` and `DeterministicFakeEmbedding` and assert the node sequence and the call count.

## Pros and Cons of the Options

### Agentic RAG

* Good, because the model decides when and how to search.
* Bad, because the number of LLM calls and the latency vary.

### Hybrid RAG

* Good, because it adds query enhancement and answer validation.
* Bad, because loops make cost and latency unpredictable.

### Deep Agents

* Good, because it provides a full agent harness (filesystem, subagents, memory).
* Bad, because it is built for autonomous agents, not a fixed pipeline.

### Plain LCEL chain

* Good, because it is the least code.
* Bad, because traces and future extensions are less structured than graph nodes.

## More Information

* LangChain retrieval patterns (2-step, agentic, hybrid): https://docs.langchain.com/oss/python/deepagents/retrieval#2-step-rag
* LangGraph agentic RAG example: https://docs.langchain.com/oss/python/langgraph/agentic-rag
* Unit testing with fake models: https://docs.langchain.com/oss/python/langchain/test/unit-testing
