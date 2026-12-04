---
status: superseded by ADR-0027
date: 2026-12-04
decision-makers: project maintainer
---

# Direct pushes to main with CI on every push

## Context and Problem Statement

[ADR-0023](0023-public-repository-and-trunk-based-workflow.md) made the repository public and required a pull request for every change to `main`. With a single maintainer who cannot approve their own pull requests, the pull request adds a branch, a merge step and a wait without adding a reviewer. How do changes reach `main`, and when does CI run?

## Decision Drivers

* `main` stays releasable.
* Every change passes the quality gates ([ADR-0025](0025-quality-gates-with-pre-push-as-the-blocking-gate.md)).
* Linear history.
* Low overhead for a single maintainer.
* The code is public: no secret or private data may ever be committed.

## Considered Options

* Direct pushes to `main`, pre-push hook as the blocking gate, CI on every push to `main`
* Pull request required for every change (ADR-0023)

## Decision Outcome

Chosen option: "Direct pushes to `main`, pre-push hook as the blocking gate, CI on every push to `main`", because the pre-push hook already runs the full deterministic suite before anything leaves the machine, and CI on `main` confirms it in a clean environment without a pull request.

The repository stays public, as in ADR-0023.

Ruleset on `main`:

* Linear history.
* Force pushes and branch deletion blocked.
* No bypass actors.
* No pull request requirement and no required status checks (a required check would reject direct pushes).

Workflow: commit on `main`, rebase on `origin/main` when it has moved, run the pre-push gate, push. The GitHub Actions CI workflow runs on every push to `main`. A red CI run on `main` is fixed by the next push before any other change. Secrets live in GitHub Actions secrets; workflows triggered from forks do not receive them, and `pull_request_target` is not used.

CI therefore reports on every push to `main` instead of blocking merges, and the pre-push hook is the blocking gate ([ADR-0025](0025-quality-gates-with-pre-push-as-the-blocking-gate.md)). Evaluation reports reach `main` the same way ([ADR-0026](0026-evaluations-reported-on-main.md)).

### Consequences

* Good, because a change reaches `main` in one step, with no branch or merge to manage.
* Good, because every commit on `main` has a CI run.
* Bad, because a change that passes locally but fails in CI is already on `main` until the next push fixes it.
* Bad, because no server-side check stops a push made without the pre-push hook.

### Confirmation

The ruleset is visible in the repository settings; a direct push to `main` is accepted and starts a CI run, visible in the Actions tab.

## Pros and Cons of the Options

### Pull request required for every change

* Good, because nothing reaches `main` without green checks.
* Bad, because with a single maintainer it adds a branch, a merge step and a wait without adding a reviewer.

## More Information

* Supersedes [ADR-0023](0023-public-repository-and-trunk-based-workflow.md).
* Rulesets: https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets
* Available rules: https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets
* Workflow triggers (`push`): https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows
* GitHub Actions billing: https://docs.github.com/en/billing/concepts/product-billing/github-actions
