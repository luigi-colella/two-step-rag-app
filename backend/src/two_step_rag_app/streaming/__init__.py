"""Streaming answers to the browser: a subset of the Agent Protocol over HTTP and SSE (ADR-0017).

Every module that depends on LangChain's experimental event streaming (`astream_events` with
`version="v3"`) or on the protocol's wire format lives in this package, so an upgrade touches
one place.
"""
