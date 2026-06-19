import yfinance as yf


def get_company_fundamentals(stock_name: str):
    """Fetch key company fundamentals/profile metrics using Yahoo Finance via `yfinance`.

    Converts AngelOne symbols ending in `-EQ` (example: `RELIANCE-EQ`) to Yahoo Finance NSE
    symbols ending in `.NS` (example: `RELIANCE.NS`), then reads `ticker.info`.

    Args:
        stock_name: AngelOne-formatted symbol (typically ends with `-EQ`).

    Returns:
        A dict containing `stock_name` and common metrics like `sector`, `industry`, `marketCap`,
        `forwardPE`, `trailingPE`, `dividendYield`, `returnOnEquity`, `debtToEquity`,
        `fiftyTwoWeekHigh`, `fiftyTwoWeekLow`. Missing fields are returned as `None`.
    """
    yahoo_symbol = stock_name.replace("-EQ", ".NS")

    try:
        ticker = yf.Ticker(yahoo_symbol)
        info = ticker.info or {}
    except Exception:
        info = {}

    return {
        "stock_name": stock_name,
        "sector": info.get("sector"),
        "industry": info.get("industry"),
        "marketCap": info.get("marketCap"),
        "forwardPE": info.get("forwardPE"),
        "trailingPE": info.get("trailingPE"),
        "dividendYield": info.get("dividendYield"),
        "returnOnEquity": info.get("returnOnEquity"),
        "debtToEquity": info.get("debtToEquity"),
        "fiftyTwoWeekHigh": info.get("fiftyTwoWeekHigh"),
        "fiftyTwoWeekLow": info.get("fiftyTwoWeekLow"),
    }
