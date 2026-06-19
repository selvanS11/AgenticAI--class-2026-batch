from typing import Annotated, Any, TypedDict

from langgraph.graph.message import add_messages


class AgentState(TypedDict, total=False):
    messages: Annotated[list[Any], add_messages]
    user_query: str
    stock_symbol: str
    quant_data: str
    research_data: str
    final_report: str
    route_decision: str
    manager_error: str
