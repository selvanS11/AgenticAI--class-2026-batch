import yfinance as yf
from datetime import datetime, timezone

def _utc_time_string_from_unix(timestamp):
    if timestamp is None:
        return None
    try:
        # Try to parse as a unix timestamp integer
        return datetime.fromtimestamp(int(timestamp), tz=timezone.utc).strftime(
            "%Y-%m-%d %H:%M:%S UTC"
        )
    except (TypeError, ValueError, OSError, OverflowError):
        # If Yahoo returns a pre-formatted date string, just return that string
        return str(timestamp)

def get_company_news(stock_name: str):
    """Fetch up to 5 recent Yahoo Finance news headlines for an NSE stock via `yfinance`.

    Converts AngelOne symbols ending in `-EQ` (example: `RELIANCE-EQ`) to Yahoo Finance NSE
    symbols ending in `.NS` (example: `RELIANCE.NS`), then reads `ticker.news`.

    Args:
        stock_name: AngelOne-formatted symbol (typically ends with `-EQ`).

    Returns:
        If headlines are available, returns a dict with `stock_name`, `article_count`, and `articles`
        (each article includes `title`, `publisher`, `link`, and `published_utc`).
        If news is missing/empty, returns a dict with a `message`.
    """
    yahoo_symbol = stock_name.replace("-EQ", ".NS")

    try:
        ticker = yf.Ticker(yahoo_symbol)
        news_items = ticker.news or []
    except Exception:
        news_items = []

    if not news_items:
        return {"message": f"No recent news was found for {stock_name}."}

    articles = []
    for item in news_items[:5]:
        # Yahoo Finance recently moved their data inside a nested content dictionary
        content = item.get("content", item)
        
        # Publisher is often moved inside another nested provider dictionary
        provider = content.get("provider", {})
        publisher = provider.get("displayName") or content.get("publisher") or item.get("publisher")
        
        # Links are often moved inside a clickThroughUrl dictionary
        click_url = content.get("clickThroughUrl", {}).get("url")
        link = click_url or content.get("url") or item.get("link")
        
        raw_time = content.get("providerPublishTime") or item.get("providerPublishTime") or content.get("pubDate")

        articles.append(
            {
                "title": content.get("title") or item.get("title"),
                "publisher": publisher,
                "link": link,
                "published_utc": _utc_time_string_from_unix(raw_time),
            }
        )

    return {
        "stock_name": stock_name,
        "article_count": len(articles),
        "articles": articles,
    }
