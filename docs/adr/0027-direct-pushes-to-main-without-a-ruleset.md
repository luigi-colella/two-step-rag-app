---
status: accepted
date: 2026-12-04
decision-makers: project maintainer
---

# Direct pushes to main without a ruleset

## Context and Problem Statement

[ADR-0024](0024-direct-pushes-to-main-with-ci-on-every-push.md) sends every change straight to `main`, makes the pre-push hook the blocking gate and runs CI on every push. It also asked for a ruleset on `main` with linear history, no force pushes or deletion and no bypass actors. The project has a single maintainer, who is the only person with write access, and changes reach `main` through one local workflow that already rebases instead of merging. Is a server-side ruleset on `main` worth keeping?

## Decision Drivers

* Low overhead for a single maintainer: as little repository configuration to set up and maintain as possible.
* `main` stays releasable and its history stays linear.
* Every change passes the quality gates ([ADR-0025](0025-quality-gates-with-pre-push-as-the-blocking-gate.md)).
* The code is public: no secret or private data may ever be committed.

## Considered Options

* Direct pushes to `main` without a ruleset; linear history and no force pushes kept by the documented workflow
* Direct pushes to `main` with a ruleset (ADR-0024)
* A classic branch protection rule on `main`

## Decision Outcome

Chosen option: "Direct pushes to `main` without a ruleset", because with a single maintainer who has sole write access, the rules it enforced (linear history, no force push, no deletion) are already followed by the workflow, and the ruleset added repository configuration without stopping any push the workflow would make.

Everything else in ADR-0024 stays:

* Workflow: commit on `main`, rebase on `origin/main` when it has moved, run the pre-push gate, push. No merge commits; `main` is never force-pushed or deleted. [`AGENTS.md`](../../AGENTS.md) states these rules for coding agents.
* The GitHub Actions CI workflow runs on every push to `main`. A red CI run on `main` is fixed by the next push before any other change.
* The pre-push hook is the blocking gate ([ADR-0025](0025-quality-gates-with-pre-push-as-the-blocking-gate.md)).
* GitHub secret scanning push protection stays enabled: it is the server-side gate for secrets, and it does not depend on a ruleset.
* Secrets live in GitHub Actions secrets; workflows triggered from forks do not receive them, and `pull_request_target` is not used.
* The repository stays public.

### Consequences

* Good, because there is no ruleset to create, review or keep in step with the workflow.
* Good, because a change still reaches `main` in one step, and every commit on `main` still has a CI run.
* Bad, because nothing on the server stops a force push, a deletion of `main` or a merge commit: a mistake by anyone with write access, including a coding agent or an automation token, rewrites or loses history until it is repaired from a local clone.
* Bad, as in ADR-0024, because a change that passes locally but fails in CI is already on `main` until the next push fixes it.

### Confirmation

The repository settings show no ruleset or branch protection rule on `main`; secret scanning push protection is enabled. `git log --merges main` is empty. A direct push to `main` is accepted and starts a CI run, visible in the Actions tab.

## Pros and Cons of the Options

### Direct pushes to `main` with a ruleset (ADR-0024)

* Good, because the server rejects force pushes, deletion of `main` and merge commits, whoever makes them.
* Bad, because it is extra repository configuration that, with a single maintainer following the workflow, rejects nothing in practice.

### Classic branch protection rule on `main`

* Good, because it can enforce the same rules as a ruleset.
* Bad, because it has the same overhead as a ruleset and, like it, rejects nothing the workflow would push.

## More Information

* Supersedes [ADR-0024](0024-direct-pushes-to-main-with-ci-on-every-push.md).
* Rulesets: https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets
* GitHub push protection: https://docs.github.com/en/code-security/secret-scanning/introduction/about-push-protection
* Workflow triggers (`push`): https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows
