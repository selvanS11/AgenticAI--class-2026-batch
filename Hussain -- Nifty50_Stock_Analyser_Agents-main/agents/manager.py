import re
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from agents.state import AgentState

_llm = ChatOpenAI(model="gpt-4o-mini", temperature=0)

# Full mapping from your CSV data
NIFTY50_DATABASE = {
    "ADANI ENTERPRISES": "ADANIENT-EQ", "ADANI PORTS": "ADANIPORTS-EQ",
    "APOLLO HOSPITALS": "APOLLOHOSP-EQ", "ASIAN PAINTS": "ASIANPAINT-EQ",
    "AXIS BANK": "AXISBANK-EQ", "BAJAJ AUTO": "BAJAJ-AUTO-EQ",
    "BAJAJ FINSERV": "BAJAJFINSV-EQ", "BAJAJ FINANCE": "BAJFINANCE-EQ",
    "BHARAT ELECTRONICS": "BEL-EQ", "BHARTI AIRTEL": "BHARTIARTL-EQ",
    "CIPLA": "CIPLA-EQ", "COAL INDIA": "COALINDIA-EQ",
    "DR REDDYS LABORATORIES": "DRREDDY-EQ", "EICHER MOTORS": "EICHERMOT-EQ",
    "GRASIM INDUSTRIES": "GRASIM-EQ", "HCL TECHNOLOGIES": "HCLTECH-EQ",
    "HDFC BANK": "HDFCBANK-EQ", "HDFC LIFE INSURANCE": "HDFCLIFE-EQ",
    "HINDALCO INDUSTRIES": "HINDALCO-EQ", "HINDUSTAN UNILEVER": "HINDUNILVR-EQ",
    "ICICIBANK": "ICICIBANK-EQ", "INDIGO": "INDIGO-EQ",
    "INFOSYS": "INFY-EQ", "ITC": "ITC-EQ",
    "JIO FINANCIAL SERVICES": "JIOFIN-EQ", "JSW STEEL": "JSWSTEEL-EQ",
    "KOTAK MAHINDRA BANK": "KOTAKBANK-EQ", "LARSEN & TOUBRO": "LT-EQ",
    "MAHINDRA & MAHINDRA": "M&M-EQ", "MARUTI SUZUKI": "MARUTI-EQ",
    "MAX HEALTHCARE": "MAXHEALTH-EQ", "NESTLE INDIA": "NESTLEIND-EQ",
    "NTPC": "NTPC-EQ", "ONGC": "ONGC-EQ",
    "POWER GRID CORPORATION": "POWERGRID-EQ", "RELIANCE INDUSTRIES": "RELIANCE-EQ",
    "SBI LIFE INSURANCE": "SBILIFE-EQ", "STATE BANK OF INDIA": "SBIN-EQ",
    "SHRIRAM FINANCE": "SHRIRAMFIN-EQ", "SUN PHARMACEUTICAL": "SUNPHARMA-EQ",
    "TATA CONSUMER PRODUCTS": "TATACONSUM-EQ", "TATA STEEL": "TATASTEEL-EQ",
    "TATA CONSULTANCY SERVICES": "TCS-EQ", "TECH MAHINDRA": "TECHM-EQ",
    "TITAN COMPANY": "TITAN-EQ", "TRENT": "TRENT-EQ",
    "ULTRATECH CEMENT": "ULTRACEMCO-EQ", "WIPRO": "WIPRO-EQ",
    "ETERNAL": "ETERNAL-EQ", "TMPV": "TMPV-EQ"
}

def manager_node(state: AgentState):
    user_query = state.get("user_query", "")
    prev_symbol = state.get("stock_symbol", "")

    system_prompt = (
        "You are a Financial Extraction Tool. Your job is to extract the stock symbol from the query.\n\n"
        "RULES:\n"
        "1. If the user mentions a stock, return its full TICKER (e.g., RELIANCE-EQ).\n"
        "2. If the user refers to 'this stock' or 'the same company', return the PREVIOUS_SYMBOL.\n"
        "3. If they ask for multiple stocks, identify the most prominent one.\n"
        "4. Return ONLY the ticker. No sentences.\n\n"
        f"PREVIOUS_SYMBOL CONTEXT: {prev_symbol}\n"
        f"SUPPORTED NAMES: {list(NIFTY50_DATABASE.keys())}"
    )
    
    response = _llm.invoke([
        SystemMessage(content=system_prompt),
        HumanMessage(content=f"User Query: {user_query}")
    ])
    
    extracted = str(response.content).strip().upper()
    valid_symbols = set(NIFTY50_DATABASE.values())

    # 1. Direct Ticker Match
    if extracted in valid_symbols:
        return {"stock_symbol": extracted, "manager_error": "", "messages": [HumanMessage(content=user_query)]}

    # 2. Context Match (Handling "this company")
    if "PREVIOUS" in extracted or extracted == prev_symbol:
        if prev_symbol:
            return {"stock_symbol": prev_symbol, "manager_error": "", "messages": [HumanMessage(content=user_query)]}

    # 3. Fuzzy/Partial Match Loop (Fixes "HDFC" -> "HDFCBANK-EQ")
    for name, ticker in NIFTY50_DATABASE.items():
        # Check if the extracted word is inside the official name (e.g., "HDFC" is in "HDFC BANK")
        if extracted in name or name in extracted or extracted in ticker:
            return {"stock_symbol": ticker, "manager_error": "", "messages": [HumanMessage(content=user_query)]}

    # 4. Error Fallback
    return {
        "stock_symbol": "",
        "manager_error": f"I couldn't find a Nifty 50 match for '{extracted}'. Try using the full name (e.g., HDFC Bank).",
        "messages": [HumanMessage(content=user_query)]
    }