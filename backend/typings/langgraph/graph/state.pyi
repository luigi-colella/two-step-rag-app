# Type stubs for the parts of langgraph.graph.state the application uses.

from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from typing import Any, Literal, Protocol

from langchain_core.runnables import RunnableConfig

type _Node[StateT] = Callable[[StateT], Awaitable[Any]] | Callable[[StateT], Any]
type _StreamMode = Literal["values", "updates", "messages", "custom"]

# What `astream_events(version="v3")` gives: protocol events, and a way to stop.
class GraphRunStream(Protocol):
    def __aiter__(self) -> AsyncIterator[Mapping[str, Any]]: ...
    async def abort(self) -> None: ...

class CompiledStateGraph[InputT, OutputT]:
    async def ainvoke(self, state: InputT, /, config: RunnableConfig | None = None) -> OutputT: ...
    def astream(
        self,
        state: InputT,
        /,
        config: RunnableConfig | None = None,
        *,
        stream_mode: _StreamMode = "values",
    ) -> AsyncIterator[Any]: ...
    def astream_events(
        self,
        state: InputT,
        /,
        config: RunnableConfig | None = None,
        *,
        version: Literal["v3"],
        transformers: Sequence[Callable[[tuple[str, ...]], Any]] | None = None,
    ) -> Awaitable[GraphRunStream]: ...

class StateGraph[StateT, InputT, OutputT]:
    def __init__(
        self,
        state_schema: type[StateT],
        *,
        input_schema: type[InputT],
        output_schema: type[OutputT],
    ) -> None: ...
    def add_node(self, node: str, action: _Node[StateT]) -> None: ...
    def add_edge(self, start_key: str, end_key: str) -> None: ...
    def add_conditional_edges(
        self, source: str, path: Callable[[StateT], str], path_map: list[str]
    ) -> None: ...
    def compile(self, *, name: str | None = None) -> CompiledStateGraph[InputT, OutputT]: ...
