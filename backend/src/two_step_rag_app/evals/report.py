"""The report of a run: a Markdown page for people and a JSON file for the next run.

Both go to `docs/evals/reports/` as `YYYY-MM-DD-<short-sha>.md` and `.json` (ADR-0026). The
JSON file keeps every score, so the next report computes its changes from data, not from the
Markdown of an earlier one.
"""

from collections import Counter
from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from two_step_rag_app.db.models import AnswerStatus
from two_step_rag_app.evals.evaluators import METRICS

SHORT_SHA_LENGTH = 7

_STATUS_TITLES = {
    AnswerStatus.SUPPORTED: "Supported",
    AnswerStatus.UNSUPPORTED: "Unsupported",
    AnswerStatus.NOT_FOUND: "Not found",
}

_PASSED, _FAILED, _NONE = "✅", "❌", "-"

FAILURE_EXCERPT_LENGTH = 600
"""Characters of an Answer shown under "Questions that failed a check"."""


class QuestionResult(BaseModel):
    """One question of the run: the Answer and its scores."""

    model_config = ConfigDict(frozen=True)

    id: str
    question: str
    answerable: bool
    reference: str
    answer: str
    status: AnswerStatus
    cited_sources: tuple[str, ...]
    scores: dict[str, bool]
    """Pass or fail by metric key; a metric that does not apply is absent."""

    @property
    def failed(self) -> list[str]:
        """Keys of the metrics the Answer failed, in the order of `METRICS`."""
        return [metric.key for metric in METRICS if self.scores.get(metric.key) is False]


class MetricValue(BaseModel):
    """How many Answers passed a metric, out of those it applies to."""

    passed: int
    scored: int

    @property
    def share(self) -> float | None:
        """The share of passes; `None` when the metric applied to no Answer."""
        return self.passed / self.scored if self.scored else None


class RunReport(BaseModel):
    """Everything a report shows about one run."""

    model_config = ConfigDict(frozen=True)

    day: date
    commit: str
    ref: str
    note: str
    dataset_version: str
    corpus_files: int
    configuration: dict[str, str]
    experiment_url: str | None
    questions: tuple[QuestionResult, ...]

    @property
    def name(self) -> str:
        """The file name of the report, without extension."""
        return f"{self.day.isoformat()}-{self.commit[:SHORT_SHA_LENGTH]}"

    def metric(self, key: str) -> MetricValue:
        """Count the passes of the metric `key` over every question."""
        scores = [q.scores[key] for q in self.questions if key in q.scores]
        return MetricValue(passed=sum(scores), scored=len(scores))

    def statuses(self) -> Counter[AnswerStatus]:
        """Count the Answers of each Answer Status."""
        return Counter(question.status for question in self.questions)


def _percent(share: float | None) -> str:
    return _NONE if share is None else f"{share:.0%}"


def _change(current: float | None, previous: float | None) -> str:
    if current is None or previous is None:
        return _NONE
    points = round((current - previous) * 100)
    return f"{points:+d} pts" if points else "="


def _cell(text: str) -> str:
    """Write `text` on one line without trailing spaces, as a table cell or a list item."""
    return " ".join(text.split()).replace("|", "\\|")


def _comparable(report: RunReport, previous: RunReport | None) -> RunReport | None:
    if previous is not None and previous.dataset_version == report.dataset_version:
        return previous
    return None


def _header(report: RunReport, previous: RunReport | None) -> list[str]:
    lines = [
        f"# Evaluation report {report.day.isoformat()} · {report.commit[:SHORT_SHA_LENGTH]}",
        "",
        f"Ref `{report.ref}` at commit `{report.commit}`.",
    ]
    if report.note:
        lines += ["", f"Note: {report.note}"]
    lines.append("")
    if report.experiment_url:
        lines.append(f"LangSmith experiment: <{report.experiment_url}>")
    else:
        lines.append("Not recorded in LangSmith: the run had no `LANGSMITH_API_KEY`.")
    lines.append("")
    if previous is None:
        lines.append("No earlier report: no changes are shown.")
    elif _comparable(report, previous) is None:
        lines.append(
            f"Compared with [{previous.name}]({previous.name}.md), which used another dataset "
            "version: no changes are shown."
        )
    else:
        lines.append(
            f"Changes are against the previous report, [{previous.name}]({previous.name}.md)."
        )
    return lines


def _configuration(report: RunReport) -> list[str]:
    answerable = sum(question.answerable for question in report.questions)
    rows = {
        **report.configuration,
        "Dataset": (
            f"{len(report.questions)} questions ({answerable} answerable, "
            f"{len(report.questions) - answerable} unanswerable) over {report.corpus_files} "
            f"files, version `{report.dataset_version}`"
        ),
    }
    return [
        "## Configuration",
        "",
        "| Setting | Value |",
        "|---|---|",
        *(f"| {name} | {_cell(value)} |" for name, value in rows.items()),
    ]


def _metrics(report: RunReport, previous: RunReport | None) -> list[str]:
    lines = [
        "## Metrics",
        "",
        "| Metric | Kind | Score | Passed | Change | What it measures |",
        "|---|---|---|---|---|---|",
    ]
    for metric in METRICS:
        value = report.metric(metric.key)
        before = None if previous is None else previous.metric(metric.key).share
        lines.append(
            f"| {metric.title} | {metric.kind.value} | {_percent(value.share)} | "
            f"{value.passed}/{value.scored} | {_change(value.share, before)} | "
            f"{metric.description} |"
        )
    return lines


def _statuses(report: RunReport, previous: RunReport | None) -> list[str]:
    counts = report.statuses()
    earlier = None if previous is None else previous.statuses()
    lines = ["## Answer Statuses", "", "| Status | Answers | Change |", "|---|---|---|"]
    for status, title in _STATUS_TITLES.items():
        change = _NONE if earlier is None else f"{counts[status] - earlier[status]:+d}"
        lines.append(f"| {title} | {counts[status]} | {change} |")
    return lines


def _questions(report: RunReport) -> list[str]:
    titles = " | ".join(metric.title for metric in METRICS)
    lines = [
        "## Questions",
        "",
        f"| Question | Expected | Status | {titles} |",
        "|---|---|---|" + "---|" * len(METRICS),
    ]
    for question in report.questions:
        marks = " | ".join(
            _NONE
            if metric.key not in question.scores
            else (_PASSED if question.scores[metric.key] else _FAILED)
            for metric in METRICS
        )
        expected = "answer" if question.answerable else "Not found"
        status = _STATUS_TITLES[question.status]
        lines.append(f"| `{question.id}` | {expected} | {status} | {marks} |")
    return lines


def _failures(report: RunReport) -> list[str]:
    failed = [question for question in report.questions if question.failed]
    lines = ["## Questions that failed a check", ""]
    if not failed:
        return [*lines, "None."]
    titles = {metric.key: metric.title for metric in METRICS}
    for question in failed:
        answer = question.answer
        if len(answer) > FAILURE_EXCERPT_LENGTH:
            answer = answer[:FAILURE_EXCERPT_LENGTH].rstrip() + "…"
        cited = ", ".join(question.cited_sources) or "none"
        lines += [
            f"### `{question.id}`",
            "",
            f"- **Failed:** {', '.join(titles[key] for key in question.failed)}",
            f"- **Question:** {_cell(question.question)}",
            f"- **Answer** ({_STATUS_TITLES[question.status]}, cites {cited}): {_cell(answer)}",
            f"- **Reference:** {_cell(question.reference)}",
            "",
        ]
    return lines[:-1]


def render_markdown(report: RunReport, previous: RunReport | None) -> str:
    """Write the report as Markdown, with changes against `previous` if comparable."""
    comparable = _comparable(report, previous)
    sections = [
        _header(report, previous),
        _configuration(report),
        _metrics(report, comparable),
        _statuses(report, comparable),
        _questions(report),
        _failures(report),
    ]
    return "\n\n".join("\n".join(section) for section in sections) + "\n"


def previous_report(directory: Path, name: str) -> RunReport | None:
    """Return the latest report in `directory` other than `name`; `None` if there is none.

    Report names start with their date, so the latest is the last in name order.
    """
    earlier = sorted(path for path in directory.glob("*.json") if path.stem != name)
    if not earlier:
        return None
    return RunReport.model_validate_json(earlier[-1].read_text(encoding="utf-8"))


def write_report(directory: Path, report: RunReport) -> Path:
    """Write the report's Markdown and JSON files into `directory`; return the Markdown file."""
    directory.mkdir(parents=True, exist_ok=True)
    previous = previous_report(directory, report.name)
    markdown = directory / f"{report.name}.md"
    markdown.write_text(render_markdown(report, previous), encoding="utf-8", newline="\n")
    (directory / f"{report.name}.json").write_text(
        report.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return markdown
