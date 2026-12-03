---
status: accepted
date: 2026-12-03
decision-makers: project maintainer
---

# Deterministic answer reliability signals

## Context and Problem Statement

Users need to know how far they can trust each answer. How does the system measure and show answer reliability?

## Decision Drivers

* The signal must say something about *this* answer, not about the model in general.
* No recognised standard defines a numeric reliability threshold for RAG answers.
* The signal must be deterministic and fully testable.
* It must never present an unsupported answer as reliable.

## Considered Options

* Deterministic signals: retrieval cutoff, validated citations, answer status
* A per-answer groundedness score from an NLI checker with numeric thresholds
* A model-level reliability badge (for example a public hallucination-rate figure)
* A confidence score from token log-probabilities

## Decision Outcome

Chosen option: "Deterministic signals", because they describe the specific answer, need no calibration against a threshold nobody has standardised, and can be tested exactly.

Every answer gets an **Answer Status**:

| Status | Condition |
|---|---|
| **Not found** | No retrieved chunk passes the retrieval cutoff, or the model states the documents do not contain the answer. The system abstains: "Not found in your documents". |
| **Supported** | The answer contains at least one `[n]` citation and every citation points to a chunk that was retrieved for this question. |
| **Unsupported** | The answer has no valid citation, or cites a chunk that was not retrieved. The answer is shown with a warning. |

The UI also shows the name of the model that generated the answer and invites the user to check the cited sources.

### Consequences

* Good, because the status is exact and explainable: the user can open every citation.
* Good, because every branch is covered by unit tests with fake models.
* Bad, because a cited chunk may still not support the sentence that cites it; citations prove provenance, not entailment. A groundedness checker can be added later as a new decision.

### Confirmation

Unit tests for each status; deterministic evaluators in the evaluation suite ([ADR-0020](0020-evaluations-with-langsmith-and-openevals.md)) report the status distribution, correct abstention and citation validity.

## Pros and Cons of the Options

### NLI groundedness score with thresholds

* Good, because it estimates whether claims are entailed by the sources.
* Bad, because there is no standard threshold: NIST AI 600-1 and the EU AI Act (Art. 15(3)) ask providers to measure and declare accuracy, without fixing numbers; vendor defaults range from 0.5 to 0.7.
* Bad, because the best open checkers reach about 75–80% balanced accuracy on LLM-AggreFact and RAGTruth, and score near 50% on the harder FaithBench, so the score is a routing signal, not proof.
* Bad, because none of 13 popular open-source RAG applications surveyed (Dify, Open WebUI, RAGFlow, AnythingLLM, PrivateGPT, LlamaIndex, LightRAG, GraphRAG, Onyx, FastGPT, Haystack, Kotaemon, MaxKB) computes such a score by default; the common practice is a retrieval cutoff, a "not found" message and citations.

### Model-level reliability badge

* Good, because it is trivial to show.
* Bad, because it is identical for every answer and measures summarisation on public benchmarks, not retrieval over the user's documents.

### Log-probability confidence

* Good, because it is cheap.
* Bad, because it measures fluency, not grounding.

## More Information

* NIST AI 600-1: https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.600-1.pdf
* EU AI Act Article 15: https://artificialintelligenceact.eu/article/15/
* AWS Bedrock contextual grounding (0.7 starting point): https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails-contextual-grounding-check.html
* Vertex AI check grounding (0.6 default): https://docs.cloud.google.com/generative-ai-app-builder/docs/check-grounding
* DeepEval faithfulness (0.5 default): https://deepeval.com/docs/metrics-faithfulness
* Vectara HHEM: https://huggingface.co/vectara/hallucination_evaluation_model
* LLM-AggreFact leaderboard: https://llm-aggrefact.github.io/
* FaithBench: https://arxiv.org/abs/2410.13210
