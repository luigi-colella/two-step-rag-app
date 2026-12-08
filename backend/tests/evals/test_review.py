"""The review tool shows each question with its evidence and saves every verdict at once."""

import runpy
import sys
import warnings
from pathlib import Path

import pytest
from evals_fakes import OFFICE_HOURS, UNANSWERABLE
from textual.containers import VerticalScroll
from textual.widgets import Input, Static

from two_step_rag_app.evals import review as review_module
from two_step_rag_app.evals.dataset import EvalQuestion, Review, load_questions, save_questions
from two_step_rag_app.evals.review import NO_SOURCE, ReviewApp, SourceBlock, main

FILLER = "\n\n".join(f"Paragraph {n} says nothing about the office." for n in range(40))
GUIDE = f"# Office\n\n{FILLER}\n\nThe office opens at nine every weekday.\n\n{FILLER}\n"
OTHER = "# Other\n\nSaturdays are closed.\n"
SOURCES = {"guide.md": GUIDE, "other.md": OTHER}

QUOTED = OFFICE_HOURS.model_copy(
    update={
        "sources": ("guide.md", "other.md"),
        "evidence": ("The office opens at nine every weekday.", "Saturdays are closed."),
    }
)


def questions_file(tmp_path: Path, *questions: EvalQuestion) -> Path:
    path = tmp_path / "questions.yaml"
    save_questions(path, questions or (QUOTED, UNANSWERABLE))
    return path


def text_of(app: ReviewApp, selector: str) -> str:
    return str(app.query_one(selector, Static).content)


async def test_the_review_starts_at_the_first_question_without_a_verdict(tmp_path: Path) -> None:
    approved = QUOTED.model_copy(update={"review": Review(status="approved")})
    path = questions_file(tmp_path, approved, UNANSWERABLE)
    app = ReviewApp(path, load_questions(path), SOURCES)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()

        assert app.index == 1
        assert "[bold]unanswerable[/]  2/2" in text_of(app, "#question-text")
        assert "1 approved · 0 rejected · 1 to review" in text_of(app, "#question-text")
        assert NO_SOURCE in [str(widget.content) for widget in app.query(Static)]
        assert text_of(app, "#evidence-text") == "[dim]No evidence.[/]"


async def test_quoted_passages_are_highlighted_and_scrolled_into_view(tmp_path: Path) -> None:
    path = questions_file(tmp_path)
    app = ReviewApp(path, load_questions(path), SOURCES)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()
        document = app.query_one("#document", VerticalScroll)
        quoted = [block for block in app.query(SourceBlock) if block.quoted]

        assert [str(block.content) for block in quoted] == [
            "The office opens at nine every weekday.",
            "Saturdays are closed.",
        ]
        assert document.scroll_y > 0
        first = document.scroll_y
        await pilot.press("n")
        await pilot.pause()
        assert document.scroll_y > first
        await pilot.press("n")
        await pilot.pause()
        assert document.scroll_y == first
        evidence = text_of(app, "#evidence-text")
        assert "[green]guide.md[/]" in evidence
        assert "[green]other.md[/]" in evidence


async def test_a_quote_not_in_the_sources_is_flagged(tmp_path: Path) -> None:
    wrong = QUOTED.model_copy(update={"evidence": ("The office opens at ten.",)})
    path = questions_file(tmp_path, wrong)
    app = ReviewApp(path, load_questions(path), SOURCES)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.pause()

        assert "[red]not found[/]" in text_of(app, "#evidence-text")
        assert "Some evidence is not in the sources" in text_of(app, "#question-text")
        assert not [block for block in app.query(SourceBlock) if block.quoted]


async def test_approving_saves_the_verdict_and_moves_to_the_next_question(tmp_path: Path) -> None:
    path = questions_file(tmp_path)
    app = ReviewApp(path, load_questions(path), SOURCES)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press("a")
        await pilot.pause()

        assert load_questions(path)[0].review == Review(status="approved")
        assert app.index == 1


async def test_rejecting_asks_for_a_note_and_saves_it(tmp_path: Path) -> None:
    path = questions_file(tmp_path)
    app = ReviewApp(path, load_questions(path), SOURCES)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press("r")
        await pilot.pause()
        assert app.query_one("#note", Input).has_class("editing")
        await pilot.press(*"Wrong hours ", "enter")
        await pilot.pause()

        assert load_questions(path)[0].review == Review(status="rejected", note="Wrong hours")
        assert not app.query_one("#note", Input).has_class("editing")
        assert "Note[/]       Wrong hours" in text_of(app, "#question-text")
        assert app.index == 0


async def test_a_note_can_be_edited_or_cancelled(tmp_path: Path) -> None:
    noted = QUOTED.model_copy(update={"review": Review(status="approved", note="Fine.")})
    path = questions_file(tmp_path, noted, UNANSWERABLE)
    app = ReviewApp(path, load_questions(path), SOURCES)

    async with app.run_test(size=(120, 40)) as pilot:
        await pilot.press("k", "e")
        await pilot.pause()
        note = app.query_one("#note", Input)
        assert note.value == "Fine."
        await pilot.press("x", "escape")
        await pilot.pause()

        assert not note.has_class("editing")
        assert load_questions(path)[0].review == Review(status="approved", note="Fine.")
        await pilot.press("r")
        await pilot.press("escape")
        await pilot.pause()
        assert load_questions(path)[0].review == Review(status="rejected", note="Fine.")


async def test_a_note_needs_a_verdict_first(tmp_path: Path) -> None:
    path = questions_file(tmp_path)
    app = ReviewApp(path, load_questions(path), SOURCES)

    async with app.run_test(size=(120, 40), notifications=True) as pilot:
        await pilot.press("e")
        await pilot.pause()

        assert not app.query_one("#note", Input).has_class("editing")
        assert [n.message for n in app._notifications] == ["Approve or reject the question first."]  # noqa: SLF001  # pyright: ignore[reportPrivateUsage] - Textual keeps notifications there


async def test_questions_are_browsed_in_order_and_unreviewed_ones_found(tmp_path: Path) -> None:
    approved = UNANSWERABLE.model_copy(update={"review": Review(status="approved")})
    third = QUOTED.model_copy(update={"id": "third"})
    path = questions_file(tmp_path, QUOTED, approved, third)
    app = ReviewApp(path, load_questions(path), SOURCES)

    async with app.run_test(size=(120, 40), notifications=True) as pilot:
        await pilot.press("k")
        assert app.index == 0
        await pilot.press("j", "j", "j")
        assert app.index == 2
        await pilot.press("u")
        assert app.index == 0
        await pilot.press("u")
        assert app.index == 2
        await pilot.press("a", "a")
        await pilot.pause()

        assert all(question.review is not None for question in load_questions(path))
        assert app._notifications  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]
        assert list(app._notifications)[-1].message == "Every question is reviewed."  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]


def test_the_command_reviews_the_questions_file_on_its_corpus(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "guide.md").write_bytes(GUIDE.encode())
    (corpus / "other.md").write_bytes(OTHER.encode())
    path = questions_file(tmp_path)
    opened: list[ReviewApp] = []

    def run(app: ReviewApp) -> None:
        opened.append(app)

    monkeypatch.setattr(review_module.ReviewApp, "run", run)

    main([f"--corpus={corpus}", f"--questions={path}"])

    (app,) = opened
    assert app.path == path
    assert app.sources == SOURCES
    assert [question.id for question in app.questions] == ["office-hours", "unanswerable"]


def test_running_the_module_reads_the_command_line(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["two_step_rag_app.evals.review", "--help"])

    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # the module is already imported
        with pytest.raises(SystemExit) as stopped:
            runpy.run_module("two_step_rag_app.evals.review", run_name="__main__")

    assert stopped.value.code == 0
