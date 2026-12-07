"""The report shows the run's scores, its changes against a comparable run and its failures."""

from datetime import date
from pathlib import Path

from two_step_rag_app.db.models import AnswerStatus
from two_step_rag_app.evals.report import (
    FAILURE_EXCERPT_LENGTH,
    MetricValue,
    QuestionResult,
    RunReport,
    previous_report,
    render_markdown,
    write_report,
)

COMMIT = "0123456789abcdef0123456789abcdef01234567"


def question(
    id_: str = "office-hours",
    *,
    status: AnswerStatus = AnswerStatus.SUPPORTED,
    answer: str = "At nine [1].",
    **scores: bool,
) -> QuestionResult:
    return QuestionResult(
        id=id_,
        question="When does the office open?",
        answerable=status is not AnswerStatus.NOT_FOUND,
        reference="At nine.",
        answer=answer,
        status=status,
        cited_sources=("guide.md",) if status is AnswerStatus.SUPPORTED else (),
        scores=scores or {"correctness": True, "groundedness": True},
    )


def report(
    *questions: QuestionResult,
    day: date = date(2026, 12, 7),
    version: str = "v1",
    url: str | None = None,
    note: str = "",
) -> RunReport:
    return RunReport(
        day=day,
        commit=COMMIT,
        ref="main",
        note=note,
        dataset_version=version,
        corpus_files=13,
        configuration={"Chat model": "fake-model", "Judge model": "fake-judge"},
        experiment_url=url,
        questions=questions or (question(),),
    )


def test_a_metric_counts_the_answers_it_applies_to() -> None:
    run = report(
        question("a", correctness=True),
        question("b", correctness=False, groundedness=True),
        question("c", status=AnswerStatus.NOT_FOUND, correctness=True),
    )

    assert run.metric("correctness") == MetricValue(passed=2, scored=3)
    assert run.metric("groundedness").share == 1
    assert run.metric("helpfulness").share is None
    assert run.statuses()[AnswerStatus.SUPPORTED] == 2
    assert run.name == "2026-12-07-0123456"


def test_a_first_report_has_scores_but_no_changes() -> None:
    markdown = render_markdown(report(note="First run"), None)

    assert markdown.startswith("# Evaluation report 2026-12-07 · 0123456\n")
    assert "Note: First run" in markdown
    assert "Not recorded in LangSmith" in markdown
    assert "No earlier report: no changes are shown." in markdown
    assert "| Chat model | fake-model |" in markdown
    assert "1 questions (1 answerable, 0 unanswerable) over 13 files, version `v1`" in markdown
    assert "| Correctness | LLM judge | 100% | 1/1 | - |" in markdown
    assert "| Helpfulness | LLM judge | - | 0/0 | - |" in markdown
    assert "| Supported | 1 | - |" in markdown
    assert (
        "| `office-hours` | answer | Supported | - | - | - | - | - | ✅ | ✅ | - | - |" in markdown
    )
    assert markdown.endswith("## Questions that failed a check\n\nNone.\n")


def test_changes_are_shown_against_a_report_on_the_same_dataset() -> None:
    before = report(question("a", correctness=False), question("b", correctness=True))
    after = report(
        question("a", correctness=True),
        question("b", correctness=True),
        url="https://smith.example/experiment",
    )

    markdown = render_markdown(after, before)

    assert "LangSmith experiment: <https://smith.example/experiment>" in markdown
    assert "against the previous report, [2026-12-07-0123456](2026-12-07-0123456.md)" in markdown
    assert "| Correctness | LLM judge | 100% | 2/2 | +50 pts |" in markdown
    assert "| Groundedness | LLM judge | - | 0/0 | - |" in markdown
    assert "| Supported | 2 | +0 |" in markdown


def test_an_equal_score_shows_no_change() -> None:
    markdown = render_markdown(report(), report())

    assert "| Correctness | LLM judge | 100% | 1/1 | = |" in markdown


def test_no_changes_are_shown_against_another_dataset_version() -> None:
    markdown = render_markdown(report(version="v2"), report(version="v1"))

    assert "which used another dataset version: no changes are shown" in markdown
    assert "| Correctness | LLM judge | 100% | 1/1 | - |" in markdown


def test_failed_questions_are_listed_with_their_answer_and_reference() -> None:
    long_answer = "Opening | hours  \n\n" + "x" * FAILURE_EXCERPT_LENGTH
    markdown = render_markdown(
        report(
            question("a", answer=long_answer, correctness=False, groundedness=False),
            question("b", status=AnswerStatus.NOT_FOUND, answer="Not found.", correctness=False),
        ),
        None,
    )

    failures = markdown.split("## Questions that failed a check")[1]
    assert "### `a`\n\n- **Failed:** Correctness, Groundedness" in failures
    assert "- **Answer** (Supported, cites guide.md): Opening \\| hours x" in failures
    assert "x…\n- **Reference:** At nine." in failures
    assert "- **Answer** (Not found, cites none): Not found." in failures
    assert failures.endswith("- **Reference:** At nine.\n")


def test_reports_are_written_as_markdown_and_json_and_compared_with_the_latest(
    tmp_path: Path,
) -> None:
    reports = tmp_path / "reports"
    older = report(question(correctness=False), day=date(2026, 12, 1))
    latest = report(day=date(2026, 12, 5))
    write_report(reports, older)
    write_report(reports, latest)

    path = write_report(reports, report(day=date(2026, 12, 7)))

    assert path == reports / "2026-12-07-0123456.md"
    assert "against the previous report, [2026-12-05-0123456]" in path.read_text(encoding="utf-8")
    assert previous_report(reports, "2026-12-09-0123456") == report(day=date(2026, 12, 7))
    assert previous_report(reports, "2026-12-07-0123456") == latest
    assert previous_report(tmp_path, "any") is None
