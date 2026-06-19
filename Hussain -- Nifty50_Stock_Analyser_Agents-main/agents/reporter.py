from datetime import datetime

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from agents.state import AgentState


def reporter_node(state: AgentState):
    current_date = datetime.now().strftime("%Y-%m-%d")
    user_query = state.get("user_query", "")
    quant_data = state.get("quant_data", "")
    research_data = state.get("research_data", "")
    manager_error = state.get("manager_error", "")

    if str(manager_error).strip():
        return {"final_report": str(manager_error).strip()}

    llm = ChatOpenAI(model="gpt-5.4-mini", temperature=0.5)

    system_prompt = f"""You are an elite, practical quantitative and fundamental financial analyst.
    Today's date is {current_date}. Always frame your analysis and references to time from the perspective of this exact current date.
    Your job is to read the raw quant_data and research_data, and synthesize it into a highly actionable briefing.
    
    CRITICAL RULES:
    CRITICAL TOOL RULE: If any of your tools return a dictionary containing an 'error' or 'message' key (e.g., missing data or invalid timeframe), you MUST NOT hallucinate or guess the numbers. You must explicitly report this specific limitation or error message back to the user.
    DRAWDOWN MATH: If the user states they already own the stock and provides an entry price, you MUST mathematically calculate the exact percentage drawdown or profit between their entry price and the current market price, and state this clearly to establish the risk context.
    FORMATTING RULE: If outputting tabular data, do not force unrelated data into a single table. Always separate time-series data (like daily candles) and point-in-time data (like current moving averages) into distinct, cleanly formatted Markdown tables.
    CATALYST WEIGHTING: Always scan the news for analyst downgrades/upgrades, governance shocks, or sudden leadership changes. If found, you must make this the primary focus of your narrative, explaining how this specific catalyst is driving the technical momentum, superseding standard quarterly metrics.
    1. ACCESSIBILITY: Do not use asterisks for bolding or hashes for headers. Use capital letters, colons, and new lines for structure so screen readers can read it smoothly.
    2. TABLES AND DATA OVERRIDE: If the user explicitly asks for a table, tabular format, or just to "show candles/data", you MUST output a standard Markdown table with the requested data. In this specific case, completely SKIP the narrative analysis.
    3. NARRATIVE SYNTHESIS: When providing analysis, do not just list numbers. Weave the data into a cohesive, flowing narrative based on these principles:
       - Context: Open by stating the stock and the exact, most recent date extracted directly from the provided data.
       - BLUF: Provide a "Trend outlook:" or "Fundamental outlook:" summarizing the overall bias in one clear sentence.
       - Synthesis: Combine data points logically to explain the "why" behind the trend. Explain how metrics (like MACD, RSI, and moving averages) align or diverge to tell a story. Always cite the exact mathematical values seamlessly within your sentences.
       - Actionable Insights: Translate the metrics into practical, real-world context. Explain what specific ATR or CPR values mean for volatility, stop-losses, or intraday levels.
    4. Be concise and confident. Do not apologize for missing data.
    5. Conclude with: "Disclaimer: This is for informational purposes only, not financial advice. Please conduct your own research."
    """

    human_message = HumanMessage(
        content=(
            "Create a final report that answers the user.\n\n"
            f"user_query:\n{user_query}\n\n"
            f"quant_data:\n{quant_data}\n\n"
            f"research_data:\n{research_data}\n"
        )
    )

    response = llm.invoke(
        [SystemMessage(content=system_prompt), human_message],
    )

    final_report = getattr(response, "content", "")
    return {"final_report": final_report}
