"""The evaluation inputs are read, checked and versioned; the committed ones are valid."""

from pathlib import Path

import pytest
from evals_fakes import GUIDE, OFFICE_HOURS, REPOSITORY, UNANSWERABLE, dataset
from pydantic import ValidationError

from two_step_rag_app.evals.dataset import (
    QUESTIONS_HEADER,
    CorpusFile,
    EvalDataset,
    Review,
    check_sources,
    dump_questions,
    load_corpus,
    load_dataset,
    load_questions,
    save_questions,
)
from two_step_rag_app.evals.evidence import missing_evidence
from two_step_rag_app.library.uploads import prepare_upload
from two_step_rag_app.library.validation import validate_upload

CORPUS = REPOSITORY / "evals" / "corpus" / "opensource-guide"
QUESTIONS = REPOSITORY / "evals" / "dataset" / "questions.yaml"

QUESTION_YAML = """\
- id: office-hours
  question: When does the office open?
  answer: At nine.
  sources: [guide.md]
- id: unanswerable
  question: What is the capital of Australia?
  answer: Not found in your documents.
  sources: []
"""


def test_questions_are_read_in_order_with_their_sources(tmp_path: Path) -> None:
    path = tmp_path / "questions.yaml"
    path.write_text(QUESTION_YAML, encoding="utf-8")

    questions = load_questions(path)

    assert [question.id for question in questions] == ["office-hours", "unanswerable"]
    assert questions[0].sources == ("guide.md",)
    assert [question.answerable for question in questions] == [True, False]


def test_a_question_id_used_twice_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "questions.yaml"
    path.write_text(QUESTION_YAML + QUESTION_YAML, encoding="utf-8")

    with pytest.raises(ValueError, match="used more than once: office-hours, unanswerable"):
        load_questions(path)


@pytest.mark.parametrize(
    "entry",
    [
        "- {id: Office Hours, question: Q, answer: A, sources: []}",
        "- {id: office, question: '', answer: A, sources: []}",
        "- {id: office, question: Q, answer: A, sources: [], extra: 1}",
    ],
)
def test_an_invalid_question_is_refused(tmp_path: Path, entry: str) -> None:
    path = tmp_path / "questions.yaml"
    path.write_text(entry, encoding="utf-8")

    with pytest.raises(ValidationError):
        load_questions(path)


def test_the_corpus_is_every_markdown_file_by_name(tmp_path: Path) -> None:
    (tmp_path / "b.md").write_bytes(b"# B\n\nText.\n")
    (tmp_path / "a.md").write_bytes(b"# A\n\nText.\n")
    (tmp_path / "LICENSE").write_bytes(b"Licence text.\n")

    assert [corpus_file.name for corpus_file in load_corpus(tmp_path)] == ["a.md", "b.md"]


def test_a_corpus_without_markdown_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="no Markdown file"):
        load_corpus(tmp_path)


def test_a_source_outside_the_corpus_is_refused() -> None:
    wrong = OFFICE_HOURS.model_copy(update={"sources": ("guide.md", "missing.md")})

    with pytest.raises(ValueError, match=r"office-hours: missing\.md"):
        check_sources((GUIDE,), (wrong, UNANSWERABLE))


def test_the_version_changes_with_the_corpus_or_the_questions() -> None:
    edited_guide = CorpusFile(GUIDE.name, GUIDE.data + b"\nMore.\n")
    edited_question = OFFICE_HOURS.model_copy(update={"answer": "At 9:00."})

    versions = {
        dataset().version,
        EvalDataset((edited_guide,), (OFFICE_HOURS, UNANSWERABLE)).version,
        dataset(edited_question, UNANSWERABLE).version,
    }

    assert len(versions) == 3
    assert dataset().version == dataset().version


def test_evidence_and_reviews_do_not_change_the_version() -> None:
    reviewed = OFFICE_HOURS.model_copy(
        update={"evidence": ("opens at nine",), "review": Review(status="approved")}
    )

    assert dataset(reviewed, UNANSWERABLE).version == dataset().version


def test_the_questions_file_is_written_back_as_it_was_read(tmp_path: Path) -> None:
    long_answer = "At nine every weekday, " * 5 + "and never on Sundays."
    questions = (
        OFFICE_HOURS.model_copy(
            update={
                "answer": long_answer,
                "evidence": ("The office opens at nine every weekday.",),
                "review": Review(status="rejected", note="Too long."),
            }
        ),
        UNANSWERABLE.model_copy(update={"review": Review(status="approved")}),
        OFFICE_HOURS.model_copy(update={"id": "pending", "answer": "  At nine.  "}),
    )
    path = tmp_path / "questions.yaml"

    save_questions(path, questions)

    text = path.read_text(encoding="utf-8")
    assert text.startswith(QUESTIONS_HEADER + "\n- id: office-hours\n")
    assert "  answer: >-\n    At nine every weekday," in text
    assert "  sources: [guide.md]\n" in text
    assert "  sources: []\n" in text
    assert "  review:\n    status: rejected\n    note: Too long.\n" in text
    assert "  review:\n    status: approved\n\n" in text
    assert load_questions(path) == questions
    assert dump_questions(load_questions(path)) == text


def test_the_committed_questions_file_is_in_canonical_form() -> None:
    assert dump_questions(load_questions(QUESTIONS)) == QUESTIONS.read_text(encoding="utf-8")


def test_every_answerable_committed_question_quotes_its_sources() -> None:
    committed = load_dataset(CORPUS, QUESTIONS)
    sources = {corpus_file.name: corpus_file.data.decode() for corpus_file in committed.corpus}

    assert missing_evidence(committed.questions, sources) == []


def test_the_committed_dataset_is_valid_and_balanced() -> None:
    committed = load_dataset(CORPUS, QUESTIONS)

    answerable = [question for question in committed.questions if question.answerable]
    assert 45 <= len(committed.questions) <= 60
    assert len(committed.questions) - len(answerable) >= 5
    assert {source for q in answerable for source in q.sources} == {
        corpus_file.name for corpus_file in committed.corpus
    }


@pytest.mark.parametrize("path", sorted(CORPUS.glob("*.md")), ids=lambda path: path.name)
def test_every_corpus_file_is_accepted_at_upload(path: Path) -> None:
    data = path.read_bytes()

    prepared = prepare_upload(path.name, len(data), validate_upload(path.name, data))

    assert not prepared.scripts
    assert prepared.front_matter.data is not None
