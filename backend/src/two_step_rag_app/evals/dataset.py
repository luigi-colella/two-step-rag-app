"""The evaluation inputs: the corpus of Markdown files and the questions about it.

Both live in the repository (`evals/corpus/`, `evals/dataset/`), so every run of a commit uses
the same inputs. Their version is a hash of both: runs on different versions are not comparable
question by question.

The questions file also records, for each question, the passages of the corpus that support its
reference answer (`evidence`) and the verdict of the person who reviewed it (`review`). Neither
is an input of a run, so neither changes the version. `dump_questions` writes the file in one
canonical form, which the review tool rewrites without spurious changes.
"""

import hashlib
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter


class Review(BaseModel):
    """A person's verdict on a question and its reference answer."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: Literal["approved", "rejected"]
    note: str = ""
    """Why the question was rejected, or what to change; empty when there is nothing to say."""


class EvalQuestion(BaseModel):
    """A question with its reference answer and the corpus files that answer it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")
    question: str = Field(min_length=1)
    answer: str = Field(min_length=1)
    """The reference answer; for an unanswerable question, the Abstention."""
    sources: tuple[str, ...]
    """File names of the corpus files containing the answer; empty when none does."""
    evidence: tuple[str, ...] = ()
    """Passages of the sources that support the reference answer, quoted as plain text: link
    targets, emphasis and line breaks may be left out (see `evidence.locate_evidence`)."""
    review: Review | None = None
    """The reviewer's verdict; `None` until the question is reviewed."""

    @property
    def answerable(self) -> bool:
        """Whether the corpus answers the question: if not, the right Answer is "Not found"."""
        return bool(self.sources)


_QUESTIONS = TypeAdapter(list[EvalQuestion])

_RUN_INPUTS = {"id", "question", "answer", "sources"}
"""The fields of a question that a run uses: they alone make the dataset version."""

QUESTIONS_HEADER = """\
# Evaluation questions over the corpus in evals/corpus/ (ADR-0026, ADR-0033).
#
# Each entry has:
#   id        unique and stable: reports compare runs question by question through it
#   question  asked as the first Question of a new Conversation
#   answer    the reference answer, written from the corpus
#   sources   the corpus files that contain the answer; empty when the corpus does not answer
#             the question, and the expected Answer is the Abstention ("Not found")
#   evidence  passages of the sources that support the answer, quoted as plain text
#   review    the reviewer's verdict: status approved or rejected, and an optional note
#
# Questions, reference answers and evidence were drafted by an LLM from the corpus; a person
# reviews each one against its source (docs/evals.md). The review tool rewrites this file:
#   uv run python -m two_step_rag_app.evals.review --corpus ... --questions ...
"""
"""The comment at the top of the questions file."""

FOLDED_LENGTH = 72
"""Strings longer than this are written as folded block scalars, wrapped for reading."""


class _FlowList(list[str]):
    """A list written on one line, such as `[legal.md]`."""


class _Dumper(yaml.SafeDumper):
    """Writes long strings folded and source lists on one line."""


def _represent_string(dumper: yaml.SafeDumper, value: str) -> yaml.Node:
    style = ">" if len(value) > FOLDED_LENGTH and value == value.strip() else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)  # pyright: ignore[reportUnknownMemberType] - untyped value


def _represent_flow_list(dumper: yaml.SafeDumper, value: _FlowList) -> yaml.Node:
    return dumper.represent_sequence("tag:yaml.org,2002:seq", value, flow_style=True)


_Dumper.add_representer(str, _represent_string)
_Dumper.add_representer(_FlowList, _represent_flow_list)


def _entry(question: EvalQuestion) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "id": question.id,
        "question": question.question,
        "answer": question.answer,
        "sources": _FlowList(question.sources),
    }
    if question.evidence:
        entry["evidence"] = list(question.evidence)
    if question.review is not None:
        entry["review"] = question.review.model_dump(exclude_defaults=True)
    return entry


def dump_questions(questions: Sequence[EvalQuestion]) -> str:
    """Write `questions` as the YAML of the questions file, header included."""
    entries = [
        yaml.dump(  # pyright: ignore[reportUnknownMemberType] - untyped width
            [_entry(question)], Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=96
        )
        for question in questions
    ]
    return QUESTIONS_HEADER + "".join(f"\n{entry}" for entry in entries)


def save_questions(path: Path, questions: Sequence[EvalQuestion]) -> None:
    """Replace the questions file at `path` with `questions`."""
    path.write_text(dump_questions(questions), encoding="utf-8", newline="\n")


@dataclass(frozen=True)
class CorpusFile:
    """A Markdown file of the corpus, uploaded as one Document."""

    name: str
    data: bytes


@dataclass(frozen=True)
class EvalDataset:
    """The corpus and the questions of one evaluation run."""

    corpus: tuple[CorpusFile, ...]
    questions: tuple[EvalQuestion, ...]

    @property
    def version(self) -> str:
        """A short hash of the corpus and the questions: equal inputs, equal version."""
        digest = hashlib.sha256()
        for corpus_file in self.corpus:
            digest.update(corpus_file.name.encode())
            digest.update(hashlib.sha256(corpus_file.data).digest())
        for question in self.questions:
            digest.update(question.model_dump_json(include=_RUN_INPUTS).encode())
        return digest.hexdigest()[:12]


def load_questions(path: Path) -> tuple[EvalQuestion, ...]:
    """Read the questions of a YAML file; raise `ValueError` if one is invalid or ids repeat."""
    questions = _QUESTIONS.validate_python(yaml.safe_load(path.read_text(encoding="utf-8")))
    repeated = sorted(id_ for id_, count in Counter(q.id for q in questions).items() if count > 1)
    if repeated:
        message = f"question ids used more than once: {', '.join(repeated)}"
        raise ValueError(message)
    return tuple(questions)


def load_corpus(directory: Path) -> tuple[CorpusFile, ...]:
    """Read every `*.md` file of `directory`, by name; raise `ValueError` if there is none."""
    files = tuple(
        CorpusFile(path.name, path.read_bytes()) for path in sorted(directory.glob("*.md"))
    )
    if not files:
        message = f"no Markdown file in {directory}"
        raise ValueError(message)
    return files


def check_sources(corpus: Sequence[CorpusFile], questions: Sequence[EvalQuestion]) -> None:
    """Raise `ValueError` if a question names a source that is not a corpus file."""
    names = {corpus_file.name for corpus_file in corpus}
    unknown = sorted(
        f"{question.id}: {source}"
        for question in questions
        for source in question.sources
        if source not in names
    )
    if unknown:
        message = f"sources not in the corpus: {'; '.join(unknown)}"
        raise ValueError(message)


def load_dataset(corpus_directory: Path, questions_path: Path) -> EvalDataset:
    """Read the corpus and the questions, and check that every source is in the corpus."""
    corpus = load_corpus(corpus_directory)
    questions = load_questions(questions_path)
    check_sources(corpus, questions)
    return EvalDataset(corpus, questions)
