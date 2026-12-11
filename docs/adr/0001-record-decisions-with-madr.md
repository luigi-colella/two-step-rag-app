---
status: accepted
date: 2026-12-03
decision-makers: project maintainer
---

# Record architecture decisions with MADR 4.0

## Context and Problem Statement

base-langchain-rag is built by human developers and coding agents, often in separate sessions that share no memory. Both need to know which choices were made, why, and which alternatives were rejected, so that nobody "fixes" a deliberate decision or re-proposes a rejected option. How do we record decisions?

## Decision Drivers

* Rejected alternatives and their trade-offs must be visible, not only the outcome.
* Plain Markdown in the repository, readable by humans on GitHub and by agents with file tools.
* A clear lifecycle for decisions that stop being valid.
* A widely used format, so readers and tools already know it.

## Considered Options

* MADR 4.0 (Markdown Any Decision Records)
* Nygard-style ADRs (Context, Decision, Consequences)
* Single-paragraph ADRs

## Decision Outcome

Chosen option: "MADR 4.0", because it is the only option with dedicated sections for considered options and their pros and cons, while keeping optional sections optional.

Rules:

* ADRs live in `docs/adr/NNNN-short-title.md`, numbered sequentially, and are listed in [`docs/adr/README.md`](README.md).
* Metadata is YAML front matter (`status`, `date`, `decision-makers`).
* Status values: `proposed`, `rejected`, `accepted`, `deprecated`, `superseded by ADR-NNNN`.
* An accepted ADR is immutable. To change a decision, write a new ADR that references the old one, and change only the `status` of the old one to `superseded by ADR-NNNN`. A decision that lapses without a replacement becomes `deprecated`.
* ADRs record decisions about what the system does. Features that are not implemented get an ADR when they are introduced.
* Rationales use general drivers (portability, maturity, licensing, operability, testability, security).

### Consequences

* Good, because readers see the alternatives that were weighed and why they lost.
* Good, because history is preserved: a superseded ADR still explains the original reasoning.
* Bad, because MADR is more verbose than a one-paragraph record; optional sections are omitted when they add nothing.

### Confirmation

`AGENTS.md` instructs coding agents to read the accepted ADRs before changing related code and to supersede instead of editing. Pull request review checks that accepted ADRs were not modified except for their status line.

## Pros and Cons of the Options

### MADR 4.0

* Good, because it has explicit "Considered Options" and "Pros and Cons of the Options" sections.
* Good, because it is widely adopted and documented.
* Neutral, because many sections are optional.

### Nygard-style ADRs

* Good, because it is the original, minimal format.
* Bad, because it has no dedicated place for rejected alternatives.

### Single-paragraph ADRs

* Good, because they are fast to write.
* Bad, because the trade-offs behind a decision are usually lost.

## More Information

* MADR: https://adr.github.io/madr and https://github.com/adr/madr
* MADR status field: https://adr.github.io/madr/decisions/0008-add-status-field.html
* MADR YAML front matter: https://adr.github.io/madr/decisions/0013-use-yaml-front-matter-for-meta-data.html
