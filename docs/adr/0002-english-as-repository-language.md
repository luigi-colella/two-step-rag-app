---
status: accepted
date: 2026-12-03
decision-makers: project maintainer
---

# English as the repository language

## Context and Problem Statement

The repository is public and is read by human contributors and coding agents. In which natural language do we write committed content?

## Decision Drivers

* Public, international audience.
* Consistency between code identifiers, UI text, documentation and commit history.
* Coding agents and most libraries' documentation work in English.

## Considered Options

* English for every committed file
* English for code, another language for documentation

## Decision Outcome

Chosen option: "English for every committed file", because a single language keeps code, UI, documentation, ADRs, `AGENTS.md`, commit messages and pull requests consistent and readable by anyone.

### Consequences

* Good, because terms in [`docs/glossary.md`](../glossary.md) match identifiers in code and labels in the UI.
* Bad, because contributors who prefer another language must write in English.

### Confirmation

Pull request review. `AGENTS.md` states the rule.
