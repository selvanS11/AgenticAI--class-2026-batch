"""
graph.py — Builds and compiles the LangGraph StateGraph.

Architecture:
    START → planner_node → orchestrator_node ──┐
                               ↑               │
                               └──── router ←──┴── [eda | cleaning | feature | model | eval | report]
                                                         ↓ (all done)
                                                        END
"""

from __future__ import annotations
from langgraph.graph import StateGraph, START, END
from orchestrator import PipelineState, orchestrator_node, build_initial_plan
from sub_agents import AGENT_REGISTRY


def _make_planner(api_key: str):
    def planner(state: PipelineState) -> dict:
        return build_initial_plan(state, api_key)
    return planner


def _make_orchestrator(api_key: str):
    def orch(state: PipelineState) -> dict:
        return orchestrator_node(state, api_key)
    return orch


def _make_sub_agent(name: str, api_key: str):
    fn = AGENT_REGISTRY[name]
    def agent(state: PipelineState) -> dict:
        return fn(state, api_key)
    return agent


def _router(state: PipelineState) -> str:
    """Route from orchestrator to the next sub-agent, or END."""
    if state.get("done"):
        return END
    active = state.get("active_agent", "")
    if active in AGENT_REGISTRY:
        return active
    # Advance sequentially as fallback
    plan = state.get("plan", [])
    idx = state.get("plan_index", 0)
    if idx < len(plan):
        return plan[idx]
    return END


def build_graph(api_key: str) -> "CompiledGraph":
    builder = StateGraph(PipelineState)

    # Add nodes
    builder.add_node("planner",       _make_planner(api_key))
    builder.add_node("orchestrator",  _make_orchestrator(api_key))

    for agent_name in AGENT_REGISTRY:
        builder.add_node(agent_name, _make_sub_agent(agent_name, api_key))

    # Entry
    builder.add_edge(START, "planner")
    builder.add_edge("planner", "orchestrator")

    # Orchestrator → conditional routing to sub-agents or END
    builder.add_conditional_edges(
        "orchestrator",
        _router,
        {name: name for name in AGENT_REGISTRY} | {END: END}
    )

    # Each sub-agent returns to orchestrator
    for agent_name in AGENT_REGISTRY:
        builder.add_edge(agent_name, "orchestrator")

    return builder.compile()


def run_graph_sync(
    api_key: str,
    df_info: str,
    target_col: str,
    method: str,
    extra_instructions: str = "",
) -> PipelineState:
    """Run the full graph synchronously and return final state."""
    graph = build_graph(api_key)

    initial_state: PipelineState = {
        "messages": [],
        "df_info": df_info,
        "target_col": target_col,
        "method": method,
        "extra_instructions": extra_instructions,
        "steps": [],
        "plan": [],
        "plan_index": 0,
        "active_agent": "",
        "orchestrator_log": [],
        "report": "",
        "done": False,
    }

    final_state = graph.invoke(initial_state)
    return final_state


def stream_graph(
    api_key: str,
    df_info: str,
    target_col: str,
    method: str,
    extra_instructions: str = "",
):
    """Stream graph execution, yielding (node_name, state_update) tuples."""
    graph = build_graph(api_key)

    initial_state: PipelineState = {
        "messages": [],
        "df_info": df_info,
        "target_col": target_col,
        "method": method,
        "extra_instructions": extra_instructions,
        "steps": [],
        "plan": [],
        "plan_index": 0,
        "active_agent": "",
        "orchestrator_log": [],
        "report": "",
        "done": False,
    }

    for chunk in graph.stream(initial_state, stream_mode="updates"):
        # chunk is {node_name: state_update} dict
        for node_name, state_update in chunk.items():
            yield node_name, state_update
