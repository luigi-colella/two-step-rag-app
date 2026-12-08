"""Review the evaluation questions in the terminal: `python -m two_step_rag_app.evals.review`.

One question at a time, the screen shows the question, its reference answer, its evidence and
its source files rendered as a reader sees them, with every quoted passage highlighted. The
reviewer approves or rejects the question, optionally with a note; each verdict is saved to the
questions file at once
(`dataset.save_questions`), so the review can stop and resume at any time.
"""

import argparse
from collections.abc import Sequence
from pathlib import Path
from typing import ClassVar, Literal, cast

from rich.markup import escape
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Footer, Input, Static

from two_step_rag_app.evals.dataset import (
    EvalQuestion,
    Review,
    load_corpus,
    load_questions,
    save_questions,
)
from two_step_rag_app.evals.evidence import EvidenceSpan, evidence_spans
from two_step_rag_app.evals.markdown_view import render_markdown

_STATUS_STYLES = {"approved": "bold green", "rejected": "bold red", None: "bold yellow"}

NO_SOURCE = (
    "No source: the corpus should not answer this question, and the expected Answer is "
    '"Not found in your documents.". Approve it only if no corpus file answers it.'
)


class SourceBlock(Static):
    """A block of a source file, with the quoted passages that fall in it highlighted."""

    def __init__(self, text: Text, *, quoted: bool) -> None:
        """Show `text`; `quoted` blocks are where `n` jumps to."""
        super().__init__(text, classes="quoted" if quoted else "")
        self.quoted = quoted


class ReviewApp(App[None]):
    """The review screen; `questions` are reviewed in order and saved to `path`."""

    TITLE = "Evaluation questions review"
    CSS = """
    #question { height: auto; max-height: 45%; padding: 0 1; border: round $primary; }
    #lower { height: 1fr; }
    #evidence { width: 40%; padding: 0 1; border: round $secondary; }
    #document { width: 60%; padding: 0 1; border: round $secondary; }
    SourceBlock { margin-bottom: 1; }
    SourceBlock.quoted { border-left: thick $warning; padding-left: 1; }
    .source-title { text-style: bold reverse; margin-bottom: 1; }
    #note { dock: bottom; display: none; }
    #note.editing { display: block; }
    """
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("a", "approve", "Approve"),
        Binding("r", "reject", "Reject"),
        Binding("e", "note", "Note"),
        Binding("n", "next_quote", "Next quote"),
        Binding("j,right", "move(1)", "Next question"),
        Binding("k,left", "move(-1)", "Previous"),
        Binding("u", "next_unreviewed", "Next unreviewed"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(
        self, path: Path, questions: Sequence[EvalQuestion], sources: dict[str, str]
    ) -> None:
        """Review `questions`, whose source files' texts are `sources` (by file name)."""
        super().__init__()
        self.path = path
        self.questions = list(questions)
        self.sources = sources
        self.index = next(
            (n for n, question in enumerate(self.questions) if question.review is None), 0
        )
        self._quote = -1

    @property
    def question(self) -> EvalQuestion:
        """The question on screen."""
        return self.questions[self.index]

    def compose(self) -> ComposeResult:
        """Lay out the question on top, the evidence and the sources side by side below."""
        yield VerticalScroll(Static(id="question-text"), id="question")
        with Horizontal(id="lower"):
            yield VerticalScroll(Static(id="evidence-text"), id="evidence")
            yield VerticalScroll(id="document")
        yield Input(placeholder="Note for this question; Enter saves, Escape cancels", id="note")
        yield Footer()

    async def on_mount(self) -> None:
        """Show the first question to review."""
        await self.show()

    def _counts(self) -> str:
        reviewed = [question.review for question in self.questions if question.review is not None]
        approved = sum(review.status == "approved" for review in reviewed)
        return (
            f"{approved} approved · {len(reviewed) - approved} rejected · "
            f"{len(self.questions) - len(reviewed)} to review"
        )

    def _question_text(self, spans: list[EvidenceSpan | None]) -> str:
        question = self.question
        review = question.review
        status = "not reviewed" if review is None else review.status
        style = _STATUS_STYLES[None if review is None else review.status]
        lines = [
            (
                f"[bold]{escape(question.id)}[/]  {self.index + 1}/{len(self.questions)}  "
                f"[{style}]{status}[/]  [dim]{self._counts()}[/]"
            ),
            "",
            f"[bold]Question[/]   {escape(question.question)}",
            f"[bold]Reference[/]  {escape(question.answer)}",
            f"[bold]Sources[/]    {escape(', '.join(question.sources) or 'none')}",
        ]
        if review is not None and review.note:
            lines.append(f"[bold]Note[/]       {escape(review.note)}")
        if None in spans:
            lines.append("[bold red]Some evidence is not in the sources: see the list below.[/]")
        return "\n".join(lines)

    def _evidence_text(self, spans: list[EvidenceSpan | None]) -> str:
        if not self.question.evidence:
            return "[dim]No evidence.[/]"
        lines: list[str] = []
        for number, (quote, span) in enumerate(zip(self.question.evidence, spans, strict=True), 1):
            where = "[red]not found[/]" if span is None else f"[green]{escape(span.source)}[/]"
            lines += [f"[bold]{number}.[/] {where}", escape(quote), ""]
        return "\n".join(lines)

    def _source_widgets(self, spans: list[EvidenceSpan | None]) -> list[Static]:
        if not self.question.sources:
            return [Static(NO_SOURCE)]
        widgets: list[Static] = []
        for source in self.question.sources:
            content = self.sources.get(source, "")
            quoted = [(s.start, s.end) for s in spans if s is not None and s.source == source]
            widgets.append(Static(f" {source} ", classes="source-title", markup=False))
            for block in render_markdown(content):
                text, inside = block.highlighted(quoted)
                widgets.append(SourceBlock(text, quoted=inside))
        return widgets

    async def show(self) -> None:
        """Draw the current question, scrolled to its first quoted passage."""
        spans = evidence_spans(self.question, self.sources)
        self.query_one("#question-text", Static).update(self._question_text(spans))
        self.query_one("#evidence-text", Static).update(self._evidence_text(spans))
        document = self.query_one("#document", VerticalScroll)
        await document.remove_children()
        await document.mount_all(self._source_widgets(spans))
        document.scroll_home(animate=False)
        self._quote = -1
        # The new blocks have no size until the next refresh: scroll once they are laid out.
        self.call_after_refresh(self.action_next_quote)

    def action_next_quote(self) -> None:
        """Scroll the sources to the next block with a quoted passage, cycling."""
        blocks = [block for block in self.query(SourceBlock) if block.quoted]
        if not blocks:
            return
        self._quote = (self._quote + 1) % len(blocks)
        self.query_one("#document", VerticalScroll).scroll_to_widget(
            blocks[self._quote], animate=False, top=True
        )

    async def action_move(self, step: int) -> None:
        """Show the next (`step` 1) or previous (`step` -1) question, if there is one."""
        target = self.index + step
        if 0 <= target < len(self.questions):
            self.index = target
            await self.show()

    async def action_next_unreviewed(self) -> None:
        """Show the next question without a verdict, after the current one, cycling."""
        count = len(self.questions)
        for offset in range(1, count + 1):
            candidate = (self.index + offset) % count
            if self.questions[candidate].review is None:
                self.index = candidate
                await self.show()
                return
        self.notify("Every question is reviewed.")

    async def _decide(self, status: Literal["approved", "rejected"]) -> None:
        note = "" if self.question.review is None else self.question.review.note
        self._set_review(Review(status=status, note=note))
        await self.show()

    def _set_review(self, review: Review) -> None:
        self.questions[self.index] = self.question.model_copy(update={"review": review})
        save_questions(self.path, self.questions)

    async def action_approve(self) -> None:
        """Approve the question, then go to the next one to review."""
        await self._decide("approved")
        await self.action_next_unreviewed()

    async def action_reject(self) -> None:
        """Reject the question and ask why."""
        await self._decide("rejected")
        self.action_note()

    def action_note(self) -> None:
        """Edit the note of the question; it needs a verdict first."""
        if self.question.review is None:
            self.notify("Approve or reject the question first.", severity="warning")
            return
        note = self.query_one("#note", Input)
        note.value = self.question.review.note
        note.add_class("editing")
        note.focus()

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        """Save the note typed for the question."""
        review = cast("Review", self.question.review)  # the note opens only after a verdict
        self._set_review(review.model_copy(update={"note": event.value.strip()}))
        self._close_note()
        await self.show()

    def key_escape(self) -> None:
        """Close the note without saving it."""
        self._close_note()

    def _close_note(self) -> None:
        note = self.query_one("#note", Input)
        note.remove_class("editing")
        self.set_focus(None)


def main(argv: Sequence[str] | None = None) -> None:
    """Open the review of the questions file on its corpus."""
    parser = argparse.ArgumentParser(
        prog="python -m two_step_rag_app.evals.review",
        description="Review the evaluation questions against their source files.",
    )
    parser.add_argument("--corpus", type=Path, required=True, help="directory of the corpus")
    parser.add_argument("--questions", type=Path, required=True, help="YAML file of questions")
    arguments = parser.parse_args(argv)
    sources = {
        corpus_file.name: corpus_file.data.decode("utf-8")
        for corpus_file in load_corpus(arguments.corpus)
    }
    ReviewApp(arguments.questions, load_questions(arguments.questions), sources).run()


if __name__ == "__main__":
    main()
