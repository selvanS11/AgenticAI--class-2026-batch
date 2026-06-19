from langgraph.graph import END, START, StateGraph
from langgraph.checkpoint.memory import MemorySaver
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from agents.manager import manager_node
from agents.quant import quant_node
from agents.researcher import research_node
from agents.reporter import reporter_node
from agents.state import AgentState


_ROUTER_LLM = ChatOpenAI(model="gpt-4o-mini", temperature=0)

_ROUTER_SYSTEM_PROMPT = (
    "You are a routing assistant for a stock analysis system.\n"
    "Classify the user's request into EXACTLY one of these labels:\n"
    '- "quant" -> only math/technical indicators/prices/moving averages\n'
    '- "researcher" -> only news/fundamentals/macro/sector research\n'
    '- "both" -> general investment question (e.g., "is it a good buy") or mentions both quant and research\n'
    "Output ONLY one word: quant, researcher, or both. No punctuation. No explanation."
)


def router_node(state: AgentState):
    if state.get("manager_error"):
        return {"route_decision": "error"}

    user_query = state.get("user_query", "")
    response = _ROUTER_LLM.invoke(
        [SystemMessage(content=_ROUTER_SYSTEM_PROMPT), HumanMessage(content=user_query)]
    )
    decision = str(getattr(response, "content", "")).strip().lower()
    if decision not in {"quant", "researcher", "both"}:
        decision = "both"
    return {"route_decision": decision}


def route_from_state(state: AgentState):
    decision = str(state.get("route_decision", "both") or "").strip().lower()

    if decision == "error":
        return "reporter"
    if decision == "quant":
        return "quant"
    if decision == "researcher":
        return "researcher"
    if decision == "both":
        return ["quant", "researcher"]

    return ["quant", "researcher"]


graph = StateGraph(AgentState)

graph.add_node("manager", manager_node)
graph.add_node("router", router_node)
graph.add_node("quant", quant_node)
graph.add_node("researcher", research_node)
graph.add_node("reporter", reporter_node)

graph.add_edge(START, "manager")
graph.add_edge("manager", "router")
graph.add_conditional_edges("router", route_from_state)
graph.add_edge("quant", "reporter")
graph.add_edge("researcher", "reporter")
graph.add_edge("reporter", END)

memory = MemorySaver()
app = graph.compile(checkpointer=memory)
