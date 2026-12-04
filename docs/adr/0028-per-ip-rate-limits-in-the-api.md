---
status: accepted
date: 2026-12-05
decision-makers: project maintainer
---

# Per-IP rate limits in the api

## Context and Problem Statement

The application has no authentication in its current scope. Every upload costs embedding calls against a rate-limited, paid model API ([ADR-0006](0006-gemini-models-through-langchain.md)), and every request uses database connections. A single client must not be able to exhaust the model quota or the api for everyone else. How do we limit requests, where are the counters kept, and how does the api learn the client's address behind Caddy?

## Decision Drivers

* Protect the model quota and the api from one noisy or abusive client.
* No extra service to operate for a single-instance deployment ([ADR-0005](0005-portable-docker-compose-stack.md)).
* Typed, testable code under pyright strict, with deterministic tests.
* A maintained, permissively licensed library rather than our own algorithm.
* The limited client is the real one, not the reverse proxy.

## Considered Options

Mechanism:

* The `limits` library, with a FastAPI dependency of our own
* `slowapi`
* A token bucket written in the project
* Rate limiting in Caddy

Client address:

* uvicorn trusts `X-Forwarded-For` from any peer, set by Caddy
* uvicorn trusts only a fixed subnet for the compose network

## Decision Outcome

Chosen options: "the `limits` library, with a FastAPI dependency of our own" and "uvicorn trusts `X-Forwarded-For` from any peer, set by Caddy".

* The api counts requests per client address with `limits`' moving-window strategy and its in-memory asynchronous storage: the counters live in the api process.
* Two scopes, each configurable with the `limits` notation (`30/minute`):
  * `RATE_LIMIT_API` (default `600/minute`): every route under `/api`.
  * `RATE_LIMIT_UPLOADS` (default `30/minute`): the routes that create or reset Documents and so lead to embedding calls — upload, replace, confirm a Pending Upload, retry, retry all failed. These requests also count against the first scope.
* `/healthz`, `/readyz` and the OpenAPI document are not limited.
* A refused request gets HTTP 429 with a `Retry-After` header and a JSON body whose message tells the user how long to wait (FM-31).
* Caddy does not trust incoming `X-Forwarded-For` headers by default, so it sends the address of the connecting client. In the compose stack only Caddy, the worker and the scheduler can reach the api, so uvicorn trusts the header from any peer (`FORWARDED_ALLOW_IPS=*`). The application default stays `127.0.0.1`, which is safe when the api is reachable directly.

### Consequences

* Good, because no new service is needed and the dependency is small, MIT-licensed and maintained.
* Good, because the dependency is a plain callable: it is typed and tested without a server.
* Bad, because counters are per process and reset on restart; running several api replicas would multiply the effective limit. A shared storage (`limits` supports Redis and others) is then a configuration change plus a new service.
* Bad, because clients behind one NAT share a limit.
* Bad, because publishing the api port directly while `FORWARDED_ALLOW_IPS=*` lets clients choose their own address; the compose file publishes it only on `127.0.0.1` in the development override.

### Confirmation

Failure-mode test FM-31 (`backend/tests/failure_modes/test_fm31_rate_limit_exceeded.py`); unit tests of the dependency and of the settings validation; an entry-point test that uvicorn receives `FORWARDED_ALLOW_IPS`.

## Pros and Cons of the Options

### slowapi

* Good, because it wraps `limits` with decorators in the style of Flask-Limiter.
* Bad, because every limited endpoint must take a `request: Request` argument and its decorators are weakly typed under pyright strict.

### A token bucket written in the project

* Good, because it has no dependency.
* Bad, because it is an algorithm to maintain that a mature library already provides.

### Rate limiting in Caddy

* Good, because requests are refused before they reach Python.
* Bad, because the rate-limit module is not part of the standard Caddy build: it needs a custom image.

### Trusting a fixed subnet

* Good, because a directly published api port could not be spoofed.
* Bad, because compose assigns network ranges dynamically; a fixed subnet can collide with the host's networks.

## More Information

* limits: https://github.com/alisaifee/limits
* slowapi: https://github.com/laurentS/slowapi
* uvicorn proxy headers: https://www.uvicorn.org/deployment/#proxies-and-forwarded-headers
* Caddy `reverse_proxy` headers and `trusted_proxies`: https://caddyserver.com/docs/caddyfile/directives/reverse_proxy#defaults
