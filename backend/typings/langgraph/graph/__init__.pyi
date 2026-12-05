# Type stubs for the parts of langgraph.graph the application uses: the package's own
# annotations leave some types unknown, which strict type checking refuses.

from langgraph.graph.state import CompiledStateGraph as CompiledStateGraph
from langgraph.graph.state import StateGraph as StateGraph

START: str
END: str
