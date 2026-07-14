from app.web.bing_client import format_bing_results, parse_bing_html


SAMPLE_HTML = """
<ol id="b_results">
  <li class="b_algo">
    <h2><a href="https://example.com/weather">Guangzhou Weather</a></h2>
    <div class="b_caption">
      <p class="b_lineclamp2">Today in Guangzhou: cloudy, 28°C high, 24°C low.</p>
    </div>
  </li>
  <li class="b_algo">
    <h2><a href="https://example.com/news">Other News</a></h2>
    <div class="b_snippet">Brief news blurb without weather.</div>
  </li>
</ol>
"""


def test_parse_bing_html_extracts_snippets():
    results = parse_bing_html(SAMPLE_HTML, top_k=5)
    assert len(results) == 2
    assert results[0].title == "Guangzhou Weather"
    assert results[0].url == "https://example.com/weather"
    assert "28°C" in results[0].snippet
    assert results[1].snippet == "Brief news blurb without weather."


def test_format_bing_results_includes_snippet():
    results = parse_bing_html(SAMPLE_HTML, top_k=1)
    formatted = format_bing_results(results)
    assert "Guangzhou Weather" in formatted
    assert "URL: https://example.com/weather" in formatted
    assert "28°C" in formatted


def test_parse_bing_html_empty():
    assert parse_bing_html("<html></html>") == []
