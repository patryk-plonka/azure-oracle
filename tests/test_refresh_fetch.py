"""Page fetcher and HTML-to-text. All HTTP is mocked with respx; needs no database."""

from collections.abc import Iterator

import httpx
import pytest
import respx

from refresh import fetch
from refresh.fetch import (
    FetchContentError,
    FetchHttpError,
    PageSource,
    PageTooLargeError,
    build_http_client,
    fetch_page,
    html_to_text,
)
from refresh.findings import PageText

URL = "https://learn.microsoft.com/en-us/troubleshoot/azure/firewall/firewall-known-issues"
SOURCE = PageSource(url=URL, title="Known issues", source_type="learn_troubleshoot")
HTML = {"content-type": "text/html; charset=utf-8"}

LEARN_PAGE = """<!DOCTYPE html>
<html><head><title>Known issues | Microsoft Learn</title><style>p { color: red }</style></head>
<body>
<header><a href="/">Microsoft Learn</a></header>
<nav><ul><li>Documentation</li></ul></nav>
<main id="main">
  <nav>Breadcrumb</nav>
  <h1>Azure Firewall
      known issues</h1>
  <script>trackPage("<p>not text</p>");</script>
  <p>Updated when issues are <strong>resolved</strong>&nbsp;&amp; verified.</p>
  <table>
    <thead>
      <tr>
        <th>Issue</th>
        <th>Description</th>
        <th>Mitigation</th>
      </tr>
    </thead>
    <tbody>
      <tr>
        <td>Zones after
            deployment</td>
        <td><p>Zones can only be set</p>
            <p>during deployment.</p></td>
        <td><ul>
          <li>Redeploy.</li>
          <li>Or wait.</li>
        </ul></td>
      </tr>
      <tr><td>No mitigation</td><td></td><td>None<br>yet</td></tr>
    </tbody>
  </table>
  <ul><li>First</li><li>Second</li></ul>
  <aside>Related links</aside>
</main>
<footer>Privacy</footer>
</body></html>
"""


@pytest.fixture
def client() -> Iterator[httpx.Client]:
    with build_http_client() as http_client:
        yield http_client


def _fetch(client: httpx.Client, response: httpx.Response) -> PageText:
    with respx.mock:
        respx.get(URL).mock(return_value=response)
        return fetch_page(client, SOURCE)


# ------- HTML to text -------


def test_html_to_text_keeps_main_content_with_one_line_per_block_and_row() -> None:
    assert html_to_text(LEARN_PAGE).splitlines() == [
        "Azure Firewall known issues",
        "Updated when issues are resolved & verified.",
        "Issue | Description | Mitigation",
        "Zones after deployment | Zones can only be set during deployment. | Redeploy. Or wait.",
        "No mitigation | | None yet",
        "First",
        "Second",
    ]


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        ("<head><title>T</title></head><body><nav>N</nav><p>Body</p></body>", "Body"),
        ("<p>No body</p><p>element</p>", "No body\nelement"),
        ("<main></main><body><p>Not main</p></body>", ""),
        ("<main><p>One</main><p>Outside</p>", "One"),
        ("<main>a<br/>b<hr>c &lt;d&gt; &#8211; e</main>", "a\nbc <d> – e"),
        ("<main>trailing text", "trailing text"),
        ("<main><header><nav>menu</header><p>Kept</p></main>", "Kept"),
        ("<main><p>Kept</p></nav></td></table></pre><p>too</p></main>", "Kept\ntoo"),
    ],
    ids=[
        "body-without-main",
        "no-body",
        "empty-main",
        "subtree-only",
        "inline-and-entities",
        "unclosed-main",
        "unclosed-nav",
        "stray-end-tags",
    ],
)
def test_html_to_text_scoping(html: str, expected: str) -> None:
    assert html_to_text(html) == expected


def test_pre_keeps_its_lines_and_indentation() -> None:
    html = "<main><p>Run:</p><pre>az group\n  --name x\n\n  --y</pre><p>Done\nnow</p></main>"
    assert html_to_text(html) == "Run:\naz group\n  --name x\n  --y\nDone now"


@pytest.mark.parametrize(
    ("table", "expected"),
    [
        ("<table><tr><td>a<td>b<tr><td>c<td>d</table>after", "a | b\nc | d\nafter"),
        ("<table><td>a</td><td>b</td></table>", "a | b"),
        (
            "<table><tr><td>a<table><tr><td>x<td>y<tr><td>z</table></td><td>b</td></tr></table>",
            "a x | y z | b",
        ),
        ("<table><tr><td><pre>x\n  y</pre></td><td>b</td></tr></table>", "x y | b"),
    ],
    ids=["optional-end-tags", "implied-row", "nested-table", "pre-in-cell"],
)
def test_a_table_row_is_always_one_line(table: str, expected: str) -> None:
    assert html_to_text(f"<main>{table}</main>") == expected


# ------- Fetching -------


def test_fetch_page_returns_the_page_text(client: httpx.Client) -> None:
    page = _fetch(client, httpx.Response(200, headers=HTML, text=LEARN_PAGE))
    assert page == PageText(
        url=URL,
        title="Known issues",
        source_type="learn_troubleshoot",
        text=html_to_text(LEARN_PAGE),
    )


@respx.mock
def test_request_carries_a_generic_user_agent(client: httpx.Client) -> None:
    route = respx.get(URL).mock(return_value=httpx.Response(200, headers=HTML, text=LEARN_PAGE))
    fetch_page(client, SOURCE)
    assert route.calls.last.request.headers["user-agent"] == "azlimits-refresh/0.1"


@pytest.mark.parametrize("content_type", ["text/plain; charset=utf-8", "text/markdown"])
def test_plain_text_and_markdown_are_kept_as_is(client: httpx.Client, content_type: str) -> None:
    markdown = "# Known issues\n\n| Issue |  Fix |\n|---|---|\n| <p>é</p> | none |\n"
    headers = {"content-type": content_type}
    page = _fetch(client, httpx.Response(200, headers=headers, content=markdown.encode()))
    assert page.text == markdown


@pytest.mark.parametrize("status", [404, 500, 304])
def test_non_success_status_fails(client: httpx.Client, status: int) -> None:
    with pytest.raises(FetchHttpError):
        _fetch(client, httpx.Response(status, headers=HTML, text=LEARN_PAGE))


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF-1.7"),
        httpx.Response(200, content=b"no content type"),
        httpx.Response(200, headers=HTML, content=b"<main>\xff\xfe</main>"),
        httpx.Response(200, headers=HTML, text="<main><script>render()</script></main>"),
        httpx.Response(200, headers={"content-type": "text/plain"}, text=" \n"),
    ],
    ids=["pdf", "no-content-type", "undecodable", "html-without-text", "blank-text"],
)
def test_unusable_content_fails(client: httpx.Client, response: httpx.Response) -> None:
    with pytest.raises(FetchContentError):
        _fetch(client, response)


def test_oversized_body_stops_the_download(
    client: httpx.Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fetch, "MAX_RESPONSE_BYTES", 10)
    sent: list[int] = []

    def chunks() -> Iterator[bytes]:
        for number in range(5):
            sent.append(number)
            yield b"x" * 8

    with pytest.raises(PageTooLargeError):
        _fetch(client, httpx.Response(200, headers=HTML, content=chunks()))
    assert sent == [0, 1]


def test_limits_are_inclusive(client: httpx.Client, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fetch, "MAX_RESPONSE_BYTES", 30)
    monkeypatch.setattr(fetch, "MAX_PAGE_CHARS", 10)
    plain = {"content-type": "text/plain"}
    assert _fetch(client, httpx.Response(200, headers=plain, text="x" * 10)).text == "x" * 10
    with pytest.raises(PageTooLargeError):
        _fetch(client, httpx.Response(200, headers=plain, text="x" * 11))


# ------- Redirects -------


def _redirect(target: str) -> httpx.Response:
    return httpx.Response(301, headers={"location": target})


@respx.mock
def test_same_host_redirect_keeps_the_listed_url(client: httpx.Client) -> None:
    moved = "https://learn.microsoft.com/en-us/azure/firewall/known-issues"
    respx.get(URL).mock(return_value=_redirect(moved))
    respx.get(moved).mock(return_value=httpx.Response(200, headers=HTML, text=LEARN_PAGE))
    page = fetch_page(client, SOURCE)
    assert page.url == URL
    assert page.text == html_to_text(LEARN_PAGE)


@respx.mock
@pytest.mark.parametrize(
    "hops",
    [
        ["http://learn.microsoft.com/final"],
        ["http://learn.microsoft.com/hop", "https://learn.microsoft.com/final"],
        ["https://example.com/final"],
    ],
    ids=["http-target", "http-hop", "other-host"],
)
def test_unsafe_redirect_fails(client: httpx.Client, hops: list[str]) -> None:
    for start, target in zip([URL, *hops], hops, strict=False):
        respx.get(start).mock(return_value=_redirect(target))
    respx.get(hops[-1]).mock(return_value=httpx.Response(200, headers=HTML, text=LEARN_PAGE))
    with pytest.raises(FetchHttpError):
        fetch_page(client, SOURCE)
