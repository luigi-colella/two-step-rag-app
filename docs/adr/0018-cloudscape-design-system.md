---
status: accepted
date: 2026-12-03
decision-makers: project maintainer
---

# Cloudscape design system

## Context and Problem Statement

The UI must look professional and fit enterprise use, without the generic look of AI-generated interfaces ("AI-slop": default palettes and gradients, emoji, chatty copy, inconsistent spacing). Should we adopt an established design system, and which one?

## Decision Drivers

* Mature, accessible, actively maintained, permissive licence.
* Ready patterns for generative-AI chat with sources and citations.
* Enforced consistency of spacing and tokens, leaving little room for ad-hoc styling.
* React support.

## Considered Options

* Cloudscape (AWS)
* Carbon (IBM)
* Fluent 2, PatternFly 6, SAP UI5 Web Components, React Spectrum S2, Ant Design
* Headless accessible primitives (React Aria) with our own visual language

## Decision Outcome

Chosen option: "Cloudscape", because it ships generative-AI chat patterns that match this product (chat bubbles, prompt input, support prompts, loading states, and a distinction between sources and inline citations) and enforces consistency: spacing tokens with comfortable/compact density, `SpaceBetween` for layout, and customisation only through design tokens.

Further anti-slop measures (a `DESIGN.md`, linters against hand-written style values, a UI state catalogue, visual regression tests) are decided during implementation.

### Consequences

* Good, because layout and spacing come from the system, not from ad-hoc choices.
* Bad, because the app looks like an AWS console product.
* Bad, because there is no dedicated component for answer reliability; we compose it from popovers and status indicators.

### Confirmation

Code review: UI built from Cloudscape components and tokens.

## Pros and Cons of the Options

### Carbon

* Good, because "Carbon for AI" provides an AI label with an explainability popover, and an official MCP server exists.
* Bad, because `@carbon/ai-chat` is opinionated and its `Stack` accepts arbitrary values, so spacing consistency relies on discipline.

### Fluent 2, PatternFly 6, SAP UI5, React Spectrum S2, Ant Design

* Good, because all are mature design systems.
* Bad, because none offers generative-AI chat patterns as complete as Cloudscape's for this use case.

### Headless primitives with our own style

* Good, because it allows a distinctive identity.
* Bad, because it needs real design work and is the most exposed to generic, inconsistent results.

Excluded for licensing: Atlassian Design System (styles and assets limited to the Atlassian ecosystem).

## More Information

* Cloudscape generative-AI patterns: https://cloudscape.design/patterns/genai/generative-AI-chat/ and https://cloudscape.design/patterns/genai/conversational-bubbles
* Cloudscape spacing and theming: https://cloudscape.design/foundation/visual-foundation/spacing and https://cloudscape.design/foundation/visual-foundation/theming/
* Carbon for AI: https://carbondesignsystem.com/guidelines/carbon-for-ai/
* Atlassian Design System licence: https://atlassian.design/license
* Anthropic on avoiding generic frontend output: https://claude.com/resources/articles/improving-frontend-design-through-skills
