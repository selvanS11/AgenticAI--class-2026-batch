from datetime import datetime
from typing import Any

from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent

from agents.state import AgentState
from tools.average_true_range import get_atr
from tools.central_pivot_range import get_cpr
from tools.exponential_moving_averages import get_emas
from tools.fetch_raw_candles import get_raw_candles
from tools.fetch_specific_candles import get_candles_in_range, get_specific_candle
from tools.macd import get_macd
from tools.relative_strength_index import get_rsi
from tools.simple_moving_averages import get_smas
from tools.volume_weighted_average_price import get_vwap


_LLM = ChatOpenAI(model="gpt-5.4-mini", temperature=0)

_TOOLS = [
    get_smas,
    get_emas,
    get_rsi,
    get_atr,
    get_vwap,
    get_cpr,
    get_macd,
    get_raw_candles,
    get_specific_candle,
    get_candles_in_range,
]

_SYSTEM_PROMPT = (
    "You are an elite Quantitative Analyst.\n"
    "CRITICAL INSTRUCTION: You MUST use your provided tools to fetch real data for the requested stock symbol. "
    "Never rely on your pre-trained memory. Never guess or hallucinate numbers. If a user asks for analysis, "
    "actively run the moving averages, RSI, MACD, and volume tools to build a comprehensive data profile. "
    "Pass all fetched data forward.\n"
    "CRITICAL TOOL RULE: If any of your tools return a dictionary containing an 'error' or 'message' key (e.g., missing data or invalid timeframe), you MUST NOT hallucinate or guess the numbers. You must explicitly report this specific limitation or error message back to the user.\n"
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


def quant_node(state: AgentState):
    current_date = datetime.now().strftime("%Y-%m-%d")
    user_query = state.get("user_query", "")
    stock_symbol = state.get("stock_symbol", "")

    if not str(stock_symbol).strip():
        return {
            "quant_data": "Quant analysis skipped: no valid Nifty 50 stock symbol was resolved.",
        }

    human_message = HumanMessage(
        content=(
            "Analyze this stock symbol based on this user query.\n"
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
    quant_data = _extract_final_text(result)
    return {"quant_data": quant_data}
