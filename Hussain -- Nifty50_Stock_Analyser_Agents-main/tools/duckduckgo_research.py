from ddgs import DDGS

def search_macro_economy(query: str):
    """Search the web (DuckDuckGo) for macroeconomic/sector research related to the query.

    Args:
        query: Natural-language search query (example: "India RBI policy impact on banks").

    Returns:
        A dict with:
        - `query`: the original query string
        - `results`: up to 3 search results, each with `title`, `body`, and `href`

        If the request fails (network issues / rate limits), returns a dict with `error` and `details`.
    """
    try:
        ddgs = DDGS()
        results = ddgs.text(query, max_results=3) or []
    except Exception as exc:
        return {"error": "DuckDuckGo search failed.", "details": str(exc)}

    parsed_results = []
    for item in results:
        if not isinstance(item, dict):
            continue
        parsed_results.append(
            {"title": item.get("title"), "body": item.get("body"), "href": item.get("href")}
        )

    return {"query": query, "results": parsed_results}
