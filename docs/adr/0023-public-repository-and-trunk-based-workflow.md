---
status: superseded by ADR-0024
date: 2026-12-03
decision-makers: project maintainer
---

# Public repository and trunk-based workflow

## Context and Problem Statement

The project is open source. How is the GitHub repository configured, and how do changes reach `main`?

## Decision Drivers

* `main` is always releasable.
* Every change passes the quality gates ([ADR-0021](0021-quality-gates.md)) before merging.
* Short-lived branches and a linear history.
* Works for a single maintainer, who cannot approve their own pull requests.

## Considered Options

* Public repository, trunk-based development, ruleset on `main`
* Private repository

## Decision Outcome

Chosen option: "Public repository, trunk-based development, ruleset on `main`".

Ruleset on `main`:

* Pull request required, with 0 required approvals (GitHub does not let authors approve their own pull requests).
* Required status checks, which must be up to date with `main`.
* Squash merge only; linear history.
* Force pushes and branch deletion blocked.
* No bypass actors.

Workflow: short-lived branches from `main`, one pull request per change, squash merge. Secrets live in GitHub Actions secrets; workflows triggered from forks do not receive them, and `pull_request_target` is not used.

### Consequences

* Good, because nothing reaches `main` without green checks.
* Bad, because the code is public: no secret or private data may ever be committed ([ADR-0021](0021-quality-gates.md)).

### Confirmation

The ruleset is visible in the repository settings; a direct push to `main` is rejected.

## More Information

* Rulesets: https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets
* Available rules: https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets
* Approving pull requests: https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/reviewing-changes-in-pull-requests/approving-a-pull-request-with-required-reviews
* GitHub Actions billing: https://docs.github.com/en/billing/concepts/product-billing/github-actions
