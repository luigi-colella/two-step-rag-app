# Evaluations

Unit and end-to-end tests prove that the code behaves as specified, with fake models. Evaluations measure what they cannot: how good the real models' Answers and the retrieval are. They run by hand, never as a gate, and every run leaves a report on `main` ([ADR-0026](adr/0026-evaluations-reported-on-main.md), [ADR-0033](adr/0033-evaluation-corpus-judge-and-runner.md)).

## Corpus

[`evals/corpus/opensource-guide/`](../evals/corpus/opensource-guide/) holds the 13 English articles of the [Open Source Guides](https://github.com/github/opensource.guide), licensed CC BY 4.0: prose on starting, maintaining, funding and securing open source projects, about 34,000 words. They were adapted to the Markdown the app supports ([ADR-0029](adr/0029-langchain-markdown-splitting-and-unsupported-markdown.md)); [`evals/corpus/README.md`](../evals/corpus/README.md) gives the source commit, the licence and every change.

A test uploads each corpus file through the same checks as a user's upload, so an edit that breaks one fails the quality gate.

## Dataset

[`evals/dataset/questions.yaml`](../evals/dataset/questions.yaml) holds 52 questions, each with:

| Field | Meaning |
|---|---|
| `id` | Stable identifier, lowercase words joined by hyphens; reports compare runs question by question through it |
| `question` | Asked as the first Question of a new Conversation |
| `answer` | The reference answer, written from the corpus |
| `sources` | The corpus files that contain the answer; empty when the corpus does not answer the question |
| `evidence` | Passages of the sources that support the reference answer, quoted as plain text (link targets, emphasis and line breaks may be left out); required for every answerable question |
| `review` | The reviewer's verdict: `status` (`approved` or `rejected`) and an optional `note`; absent until reviewed |

44 questions are answerable, spread over every article (short facts, explanations, a few answers spread over two articles); 8 are not: on-topic questions the corpus leaves open (the Linux kernel's licence, GitHub Sponsors' fee) and off-topic ones (the capital of Australia). For those, the expected Answer is the Abstention, "Not found in your documents.".

The questions, reference answers and evidence were drafted by an LLM from the corpus; a person reviews them with the review tool below, and reviews every later change the same way. Tests check that every answerable question has evidence and that every quote is in its sources. Any change to the questions, reference answers, sources or corpus makes a new dataset version (a hash of them; evidence and reviews do not count), and reports only compare runs of the same version.

### Reviewing the questions

```bash
cd backend
uv run python -m two_step_rag_app.evals.review \n  --corpus ../evals/corpus/opensource-guide --questions ../evals/dataset/questions.yaml
```

A terminal screen ([Textual](https://textual.textualize.io)) shows one question at a time: on top the question, its reference answer, its sources and the verdict so far; below, the evidence quotes (each marked with the file it was found in, or *not found*) beside the source files rendered as a reader sees them (headings, lists, emphasis and link texts, without Markdown syntax; the front matter's title and description on top), with every quoted passage highlighted and scrolled into view. It opens at the first question without a verdict.

| Key | Action |
|---|---|
| `a` | Approve, and go to the next question without a verdict |
| `r` | Reject, then type a note (Enter saves, Escape skips) |
| `e` | Edit the note of a reviewed question |
| `n` | Scroll to the next quoted passage |
| `j` / `→`, `k` / `←` | Next, previous question |
| `u` | Next question without a verdict |
| `q` | Quit |

Every verdict is written to `questions.yaml` at once, in the file's canonical form, so the review can stop and resume at any time and the diff shows only the verdicts. For an unanswerable question, approve only if no corpus file answers it. Fix or remove rejected questions before the next run.

## What is measured

Each Answer gets a pass or a fail on every metric that applies to it; the report shows the share of passes.

| Metric | Kind | Applies to | Passes when |
|---|---|---|---|
| Correct abstention | deterministic | every question | the Answer is Not found exactly when `sources` is empty |
| Citation validity | deterministic | Answers that are not Abstentions | the Answer Status is Supported: at least one citation, all of given sources ([ADR-0008](adr/0008-deterministic-answer-reliability-signals.md)) |
| Retrieval hit | deterministic | answerable questions | a retrieved Chunk comes from one of `sources` |
| Expected source cited | deterministic | answerable questions | the Answer cites one of `sources` |
| Answer in English | deterministic | Answers of 8 words or more | English function words ("the", "and", "of", ...) are at least 15% of the words |
| Correctness | LLM judge | every question | the Answer agrees with the reference answer |
| Groundedness | LLM judge | Answers that are not Abstentions | the retrieved Chunks support every claim of the Answer |
| Helpfulness | LLM judge | Answers that are not Abstentions | the Answer addresses the question |
| Retrieval relevance | LLM judge | questions with retrieved Chunks | the retrieved Chunks are relevant to the question |

The judges use the prompts of [openevals](https://github.com/langchain-ai/openevals) with a model other than the pipeline's (`EVAL_JUDGE_MODEL`, default `google_genai:gemini-3.5-flash`), and give their reasoning with each verdict (visible in LangSmith). Judges are not deterministic: a few points of change between two runs can be noise. The report also counts the Answer Statuses.

## Running locally

Requirements: the backend environment (`uv sync --directory backend`), Docker (the run starts PostgreSQL with pgvector in a throwaway container), and `GOOGLE_API_KEY`. With `LANGSMITH_API_KEY` the run is also recorded as a LangSmith experiment; without it, nothing leaves the machine but the model calls.

```bash
cd backend
uv run --env-file ../.env python -m two_step_rag_app.evals \
  --corpus ../evals/corpus/opensource-guide --questions ../evals/dataset/questions.yaml \
  --reports ../docs/evals/reports --commit "$(git rev-parse HEAD)" --ref "$(git branch --show-current)" \
  --note "Why this run"
```

The run reads the api's settings (`CHAT_MODEL`, `RETRIEVAL_MIN_SIMILARITY`, `RETRIEVAL_TOP_K`) and these:

| Variable | Default | Meaning |
|---|---|---|
| `EVAL_JUDGE_MODEL` | `google_genai:gemini-3.5-flash` | `<provider>:<model>` of the judges; must differ from `CHAT_MODEL` |
| `EVAL_REQUESTS_PER_MINUTE` | `10` | Requests per minute to each chat model, the pipeline's and the judge's |
| `EVAL_EMBEDDINGS_PER_MINUTE` | `80` | Texts per minute to the embedding model, which counts each text as a request |
| `LANGSMITH_API_KEY`, `LANGSMITH_ENDPOINT` | none, US region | Record the run in LangSmith; set the endpoint for the EU region |

A run asks about 250 model requests (one or two per question, up to four judge verdicts per Answer) and embeds the corpus once; with the defaults it takes 20 to 40 minutes. If any question gets no Answer or any verdict fails (an exhausted quota, for example), the run writes no report and exits with status 1 (FM-59); a corpus file the upload checks refuse stops it before any question (FM-60).

## The `evals.yml` workflow

GitHub → Actions → **Evaluations** → Run workflow, or `gh workflow run evals.yml -f ref=main -f note="..."`.

| Input | Meaning |
|---|---|
| `ref` | Branch, tag or commit to evaluate (default `main`) |
| `note` | Free text shown at the top of the report |

The workflow checks out `ref`, runs the evaluation, and commits the report to `main` as `docs(evals): add the evaluation report of <short-sha>`, rebasing and retrying when `main` has moved meanwhile. That push starts CI like any other commit on `main`. It never runs on its own and is never a required check.

Repository secrets (Settings → Secrets and variables → Actions):

| Secret | Purpose |
|---|---|
| `GOOGLE_API_KEY` | Gemini: the pipeline, the judges and the embeddings |
| `LANGSMITH_API_KEY` | LangSmith experiments (optional: without it, the report has no experiment link) |
| `EVALS_PUSH_TOKEN` | Fine-grained personal access token for this repository only, permission *Contents: read and write*, with an expiry; a push made with the default `GITHUB_TOKEN` would not start CI. Rotate it before it expires |

An optional repository variable `LANGSMITH_ENDPOINT` selects the LangSmith region (default: EU).

## Reports

Reports live in [`docs/evals/reports/`](evals/reports/), one per run: `YYYY-MM-DD-<short-sha>.md`, with a `.json` file of the same name holding every score, which the next run reads to compute its changes. A report shows:

* the evaluated ref and commit, the note, and the LangSmith experiment link when there is one;
* the configuration: chat, judge and embedding models, retrieval cutoff, dataset size and version;
* every metric with its share of passes and the change in points against the latest earlier report of the same dataset version;
* the Answer Statuses;
* a table of every question and its verdicts (✅ pass, ❌ fail, - not applicable);
* each question that failed a check, with its Answer and the reference answer.

A report that turns out wrong is corrected or removed by a later commit.
