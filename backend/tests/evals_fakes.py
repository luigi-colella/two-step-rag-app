"""Fakes for tests of the evaluations: an LLM judge, a LangSmith dataset client, inputs."""

from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast, override

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable, RunnableLambda
from pydantic import Field

from two_step_rag_app.evals.dataset import CorpusFile, EvalDataset, EvalQuestion

REPOSITORY = Path(__file__).parents[2]


class FakeJudge(BaseChatModel):
    """A judge whose verdict is `verdict` for every prompt; it records each prompt it reads.

    With `error`, every verdict raises it instead.
    """

    verdict: bool = True
    error: Exception | None = None
    prompts: list[str] = Field(default_factory=list[str])

    @property
    @override
    def _llm_type(self) -> str:
        return "fake-judge"

    @override
    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=AIMessage("unused"))])

    def _judge(self, messages: LanguageModelInput) -> dict[str, Any]:
        """Return the verdict on the messages of openevals: dictionaries with a content."""
        if self.error is not None:
            raise self.error
        contents = (message["content"] for message in cast("list[dict[str, Any]]", messages))
        self.prompts.append("\n".join(str(content) for content in contents))
        return {"reasoning": "Fake reasoning.", "score": self.verdict}

    @override
    def with_structured_output(
        self,
        schema: dict[str, Any] | type,
        *,
        include_raw: bool = False,
        **kwargs: Any,
    ) -> Runnable[LanguageModelInput, dict[str, Any]]:
        return RunnableLambda(self._judge)


class FakeDatasetClient:
    """Records the LangSmith datasets and examples it is asked to create."""

    def __init__(self, existing: set[str] | None = None) -> None:
        """Start with the datasets named in `existing`."""
        self.datasets = set(existing or ())
        self.examples: dict[str, list[dict[str, Any]]] = {}

    def has_dataset(self, *, dataset_name: str) -> bool:
        """Whether the dataset exists."""
        return dataset_name in self.datasets

    def create_dataset(self, dataset_name: str, *, description: str) -> None:
        """Create an empty dataset."""
        assert description
        self.datasets.add(dataset_name)

    def create_examples(self, *, dataset_name: str, examples: Sequence[dict[str, Any]]) -> None:
        """Add the examples."""
        self.examples.setdefault(dataset_name, []).extend(examples)


GUIDE = CorpusFile(
    "guide.md",
    b"---\ntitle: The Guide\n---\n\n# Office\n\nThe office opens at nine every weekday.\n",
)
"""A corpus file whose words answer `office-hours` by full-text search."""

OFFICE_HOURS = EvalQuestion(
    id="office-hours",
    question="When the office opens",
    answer="At nine every weekday.",
    sources=("guide.md",),
)
"""Every word is in `GUIDE`: with fake embeddings, its Chunk passes the cutoff."""

UNANSWERABLE = EvalQuestion(
    id="unanswerable",
    question="What is the capital of Australia?",
    answer="Not found in your documents.",
    sources=(),
)
"""No word of the guide answers it: the graph abstains without calling the model."""


def dataset(*questions: EvalQuestion) -> EvalDataset:
    """Make a dataset of the guide and `questions` (both fake questions by default)."""
    return EvalDataset((GUIDE,), questions or (OFFICE_HOURS, UNANSWERABLE))
