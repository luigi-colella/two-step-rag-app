---
status: accepted
date: 2026-12-03
decision-makers: project maintainer
---

# Streaming with LangChain event streaming

## Context and Problem Statement

Answers must stream token by token to the React SPA, followed by the answer status and validated citations. The project follows LangChain best practices where they exist. How do we stream from our own FastAPI backend?

## Decision Drivers

* Follow the LangChain-recommended approach.
* Run on our own FastAPI service, without a hosted or licensed LangGraph server.
* Conversations survive restarts; a client can reconnect to a running answer.
* Streaming code isolated so a beta API can be updated in one place.

## Considered Options

* LangChain event streaming (`astream_events(version="v3")`) + `useStream` from `@langchain/react` with `HttpAgentServerAdapter`, over an Agent Protocol subset served by FastAPI
* A custom SSE endpoint fed by `astream(stream_mode=["messages", "custom"], version="v2")`
* LangGraph Agent Server

## Decision Outcome

Chosen option: "LangChain event streaming + `useStream` with `HttpAgentServerAdapter`", because LangChain recommends event streaming for frontend use cases and `HttpAgentServerAdapter` is its documented transport for custom HTTP/SSE backends.

* Backend: the api runs the graph with `astream_events(..., version="v3")` and serves the Agent Protocol subset that the adapter needs (thread commands such as `run.start`, the thread SSE stream with `event: message` frames, thread state and history).
* The `generate` node emits the final status and citations through `get_stream_writer` on a custom channel.
* Threads and replay buffers are stored in Postgres and map to our Conversations.
* The official `streaming-cookbook` example `python/react-custom-backend` is the implementation guide; it keeps threads in memory, which we replace with Postgres.
* The streaming module is isolated; LangChain package versions are pinned.

### Consequences

* Good, because the frontend uses the official hook instead of a hand-written stream parser.
* Bad, because event streaming v3 is still marked experimental (the official example suppresses a beta warning); upgrades need care.
* Bad, because there is no official Python package for the protocol; we maintain a small server implementation.

### Confirmation

Integration tests for the protocol endpoints; failure-mode tests for client disconnect and rejoin and for deleting a document during a streaming answer; E2E tests in the browser.

## Pros and Cons of the Options

### Custom SSE endpoint

* Good, because it is simpler and uses stable APIs.
* Bad, because it diverges from LangChain's recommended frontend integration.

### LangGraph Agent Server

* Good, because it implements the protocol completely.
* Bad, because self-hosting requires an Enterprise licence key, and its compose setup is documented for development only.

## More Information

* Event streaming: https://docs.langchain.com/oss/python/langchain/event-streaming and https://docs.langchain.com/oss/python/langgraph/event-streaming
* Streaming modes: https://docs.langchain.com/oss/python/langgraph/streaming
* Frontend streaming: https://docs.langchain.com/oss/python/langchain/streaming/frontend
* Transports (`HttpAgentServerAdapter`): https://reference.langchain.com/javascript/langchain-react/transports
* Agent Protocol streaming spec: https://github.com/langchain-ai/agent-protocol/tree/main/streaming
* Example backend: https://github.com/langchain-ai/streaming-cookbook/tree/main/python/react-custom-backend
* Agent Server self-hosting: https://docs.langchain.com/langsmith/deploy-to-self-hosted-overview
