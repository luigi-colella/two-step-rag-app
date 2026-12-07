"""The evaluation inputs: the corpus of Markdown files and the questions about it.

Both live in the repository (`evals/corpus/`, `evals/dataset/`), so every run of a commit uses
the same inputs. Their version is a hash of both: runs on different versions are not comparable
question by question.
"""

import hashlib
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter


class EvalQuestion(BaseModel):
    """A question with its reference answer and the corpus files that answer it."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")
    question: str = Field(min_length=1)
    answer: str = Field(min_length=1)
    """The reference answer; for an unanswerable question, the Abstention."""
    sources: tuple[str, ...]
    """File names of the corpus files containing the answer; empty when none does."""

    @property
    def answerable(self) -> bool:
        """Whether the corpus answers the question: if not, the right Answer is "Not found"."""
        return bool(self.sources)


_QUESTIONS = TypeAdapter(list[EvalQuestion])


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
            digest.update(question.model_dump_json().encode())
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
