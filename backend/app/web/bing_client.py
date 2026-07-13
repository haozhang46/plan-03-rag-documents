"""Direct Bing HTML scraper — works from China where SearXNG engines are blocked."""

import re

import httpx

NL = chr(92) + chr(110)

BING_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
}


class BingResult:
    title: str
    url: str
    snippet: str

    def __init__(self, title: str, url: str, snippet: str = ""):
        self.title = title
        self.url = url
        self.snippet = snippet


def bing_search(query: str, top_k: int = 5) -> list[BingResult]:
    """Search Bing via HTML scraping. Returns up to top_k results."""
    import urllib.parse

    encoded = urllib.parse.quote(query)
    resp = httpx.get(
        f"https://www.bing.com/search?q={encoded}&count={top_k}",
        headers=BING_HEADERS,
        timeout=10,
        follow_redirects=True,
    )
    if resp.status_code != 200:
        return []

    html = resp.text
    items: list[tuple[str, str]] = []

    # Primary: b_algo blocks
    for block in re.finditer(
        r'<li[^>]*class="[^"]*b_algo[^"]*"[^>]*>.*?'
        r'<a[^>]*href="(https?://[^"]+)"[^>]*>(.*?)</a>',
        html,
        re.DOTALL,
    ):
        url = block.group(1)
        title = re.sub(r"<[^>]+>", "", block.group(2)).strip()
        if title and not url.startswith("https://r.bing.com"):
            items.append((url, title))

    # Fallback: h2 > a pattern
    if not items:
        for match in re.finditer(r"<h2>(.*?)</h2>", html, re.DOTALL):
            a = re.search(
                r'href="(https?://[^"]+)"[^>]*>(.*?)</a>', match.group(1), re.DOTALL
            )
            if a:
                url = a.group(1)
                title = re.sub(r"<[^>]+>", "", a.group(2)).strip()
                if title:
                    items.append((url, title))

    results: list[BingResult] = []
    for url, title in items[:top_k]:
        results.append(BingResult(title=title, url=url))
    return results


def format_bing_results(results: list[BingResult]) -> str:
    """Format Bing results for tool output (with URL: prefix)."""
    if not results:
        return ""
    out: list[str] = []
    for i, r in enumerate(results, 1):
        out.append(f"{i}. {r.title}")
        out.append(f"   URL: {r.url}")
        if r.snippet:
            out.append(f"   {r.snippet}")
    return NL.join(out)
