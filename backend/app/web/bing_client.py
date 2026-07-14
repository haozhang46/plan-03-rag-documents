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


def _strip_html(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text).strip()


def _extract_snippet(block_html: str) -> str:
    """Pull a readable caption/snippet from a Bing result block."""
    patterns = [
        r'<p[^>]*class="[^"]*b_lineclamp[^"]*"[^>]*>(.*?)</p>',
        r'<div[^>]*class="[^"]*b_caption[^"]*"[^>]*>.*?<p[^>]*>(.*?)</p>',
        r'<p[^>]*class="[^"]*b_snippet[^"]*"[^>]*>(.*?)</p>',
        r'<div[^>]*class="[^"]*b_snippet[^"]*"[^>]*>(.*?)</div>',
        r'<div[^>]*class="[^"]*b_caption[^"]*"[^>]*>(.*?)</div>',
    ]
    for pattern in patterns:
        m = re.search(pattern, block_html, re.DOTALL)
        if m:
            text = _strip_html(m.group(1))
            if text:
                return text
    return ""


def parse_bing_html(html: str, top_k: int = 5) -> list[BingResult]:
    """Parse Bing SERP HTML into results (pure, no network)."""
    items: list[tuple[str, str, str]] = []

    # Primary: full b_algo blocks (title + snippet)
    for block in re.finditer(
        r'<li[^>]*class="[^"]*b_algo[^"]*"[^>]*>(.*?)</li>',
        html,
        re.DOTALL,
    ):
        block_html = block.group(0)
        a = re.search(
            r'<a[^>]*href="(https?://[^"]+)"[^>]*>(.*?)</a>',
            block_html,
            re.DOTALL,
        )
        if not a:
            continue
        url = a.group(1)
        title = _strip_html(a.group(2))
        if not title or url.startswith("https://r.bing.com"):
            continue
        items.append((url, title, _extract_snippet(block_html)))

    # Fallback: h2 > a pattern (no snippet)
    if not items:
        for match in re.finditer(r"<h2>(.*?)</h2>", html, re.DOTALL):
            a = re.search(
                r'href="(https?://[^"]+)"[^>]*>(.*?)</a>', match.group(1), re.DOTALL
            )
            if a:
                url = a.group(1)
                title = _strip_html(a.group(2))
                if title:
                    items.append((url, title, ""))

    return [
        BingResult(title=title, url=url, snippet=snippet)
        for url, title, snippet in items[:top_k]
    ]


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

    return parse_bing_html(resp.text, top_k=top_k)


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
