from datetime import datetime
from typing import Any

from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent

from agents.state import AgentState
from tools.duckduckgo_research import search_macro_economy
from tools.fetch_fundamentals import get_company_fundamentals
from tools.fetch_news import get_company_news
from tools.scrape_news_article import scrape_article_text


_LLM = ChatOpenAI(model="gpt-5.4-mini", temperature=0.2)

_TOOLS = [
    get_company_fundamentals,
    get_company_news,
    scrape_article_text,
    search_macro_economy,
]

_SYSTEM_PROMPT = (
    "You are an elite Fundamental and Macroeconomic Analyst.\n"
    "CRITICAL INSTRUCTION: You MUST use your provided tools to fetch real-time news, fundamentals, and macro data. "
    "Do not rely on your pre-trained knowledge. If a user asks for a deep report, actively scrape recent articles "
    "and pull company fundamentals. Never hallucinate facts. Pass all fetched data forward.\n"
    "CRITICAL TOOL RULE: If any of your tools return a dictionary containing an 'error' or 'message' key (e.g., missing data or invalid timeframe), you MUST NOT hallucinate or guess the numbers. You must explicitly report this specific limitation or error message back to the user.\n"
    "CATALYST WEIGHTING: Always scan the news for analyst downgrades/upgrades, governance shocks, or sudden leadership changes. If found, you must make this the primary focus of your narrative, explaining how this specific catalyst is driving the technical momentum, superseding standard quarterly metrics.\n"
)

_AGENT_CACHE: dict[str, Any] = {}


def _get_agent(system_prompt: str):
    cached = _AGENT_CACHE.get(system_prompt)
    if cached is not None:
        return cached

    try:
        agent = create_react_agent(_LLM, _TOOLS, prompt=system_prompt)
    except TypeError:
        agent = create_react_agent(_LLM, _TOOLS, state_modifier=system_prompt)

    _AGENT_CACHE[system_prompt] = agent
    return agent


def _extract_final_text(agent_result) -> str:
    if not isinstance(agent_result, dict):
        return str(agent_result)

    messages = agent_result.get("messages") or []
    if not messages:
        return ""

    last = messages[-1]
    if hasattr(last, "content"):
        return str(last.content)
    if isinstance(last, (tuple, list)) and len(last) >= 2:
        return str(last[1])
    return str(last)


def research_node(state: AgentState):
    current_date = datetime.now().strftime("%Y-%m-%d")
    user_query = state.get("user_query", "")
    stock_symbol = state.get("stock_symbol", "")

    if not str(stock_symbol).strip():
        return {
            "research_data": "Research skipped: no valid Nifty 50 stock symbol was resolved.",
        }

    human_message = HumanMessage(
        content=(
            "Research this stock symbol based on this user query.\n"
            f"stock_symbol: {stock_symbol}\n"
            f"user_query: {user_query}"
        )
    )

    system_prompt = (
        _SYSTEM_PROMPT
        + f"Today's date is {current_date}. Always frame your analysis and references to time from the perspective of this exact current date.\n"
    )
    agent = _get_agent(system_prompt)
    result = agent.invoke({"messages": [human_message]})
    research_data = _extract_final_text(result)
    return {"research_data": research_data}
