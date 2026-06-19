import requests
from bs4 import BeautifulSoup


def scrape_article_text(url: str):
    """Scrape and return readable article text from a news URL.

    The scraper downloads the page with a standard browser User-Agent, extracts all `<p>` tags,
    joins their text content, and truncates the final output to 4000 characters to protect
    downstream LLM context limits.

    Args:
        url: Full URL of the article to scrape.

    Returns:
        A dict with `url` and `article_text` (string, possibly truncated with `...`).
        If scraping fails, returns a dict with `error` and `details`.
    """
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/122.0.0.0 Safari/537.36"
        )
    }

    try:
        response = requests.get(url, headers=headers, timeout=15)
        response.raise_for_status()
    except Exception as exc:
        return {"error": f"Scraping failed for {url}.", "details": str(exc)}

    soup = BeautifulSoup(response.text, "html.parser")
    paragraphs = soup.find_all("p")

    text_parts = []
    for p in paragraphs:
        text = p.get_text(separator=" ", strip=True)
        if text:
            text_parts.append(text)

    article_text = " ".join(text_parts).strip()

    max_chars = 4000
    if len(article_text) > max_chars:
        article_text = article_text[:max_chars] + "..."

    return {"url": url, "article_text": article_text}
