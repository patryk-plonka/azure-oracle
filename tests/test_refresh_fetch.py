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
        ("<main></main><body><p>Not main</p></body>", ""),
        ("<main><p>One</main><p>Outside</p>", "One"),
        ("<main>a<br/>b<hr>c &lt;d&gt; &#8211; e</main>", "a\nb\nc <d> – e"),
        ("<main><header><nav>menu</header><p>Kept</p></main>", "Kept"),
        ("<main>A<footer>f</footer><noscript>n</noscript><template>t</template></main>", "A"),
        (
            "<main><details><summary>More</summary>Not supported</details></main>",
            "More\nNot supported",
        ),
        ("<main><blockquote>Note</blockquote>After</main><footer><nav>open", "Note\nAfter"),
        ("<main><p>Kept</p></nav></td></table></pre><p>too</p></main>", "Kept\ntoo"),
    ],
    ids=[
        "body-without-main",
        "empty-main",
        "subtree-only",
        "inline-and-entities",
        "unclosed-nav-in-header",
        "dropped-inside-main",
        "summary",
        "open-elements-after-main",
        "stray-end-tags",
    ],
)
def test_html_to_text_scoping(html: str, expected: str) -> None:
    assert html_to_text(html) == expected


@pytest.mark.parametrize(
    "html",
    [
        "<html><head><title>Known issues</title><meta",
        "<p>No body element</p>",
        "<body><p>Cut off",
        "<body><main><p>First</p><p>Cut off",
        "<main><section><header>T</section><p>Hidden by the open header</p></main>",
        "<main><div><nav>menu</div><p>Hidden by the open nav</p></main>",
    ],
    ids=["cut-in-head", "no-root", "cut-in-body", "cut-in-main", "open-header", "open-nav"],
)
def test_incomplete_page_is_never_read_in_part(html: str) -> None:
    with pytest.raises(FetchContentError):
        html_to_text(html)


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        ("<td>Deployments</td><td>800<sup>2</sup></td>", "Deployments | 800 [2]"),
        ("<td>800<sup><a href='#n'>1</a>, 2</sup> per group</td>", "800 [1, 2] per group"),
        ("<td><sup>2</sup>If you reach the limit</td>", "[2]If you reach the limit"),
        ("<td>800</sup></td>", "800"),
    ],
    ids=["value", "linked", "footnote-text", "stray-end-tag"],
)
def test_footnote_numbers_stay_apart_from_values(html: str, expected: str) -> None:
    assert html_to_text(f"<main><table><tr>{html}</tr></table></main>") == expected


@pytest.mark.parametrize(
    ("image", "expected"),
    [
        ('<img src="../media/yes-icon.svg?v=2">', "Zones | yes-icon | -"),
        ('<img src="../media/icon.svg" alt=" Supported ">', "Zones | Supported | -"),
        ('<img src="data:image/png;base64,AAAA/BB">', "Zones | image | -"),
        ("<img>", "Zones | image | -"),
    ],
    ids=["file-name", "alt", "data-uri", "no-source"],
)
def test_an_icon_in_a_table_cell_is_named(image: str, expected: str) -> None:
    html = f"<main>{image}<table><tr><td>Zones</td><td>{image}</td><td>-</td></tr></table></main>"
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


def test_client_gives_up_on_a_silent_server(client: httpx.Client) -> None:
    assert client.timeout == httpx.Timeout(30.0)


@pytest.mark.parametrize("status", [404, 500, 304, 202, 206])
def test_any_status_but_200_fails(client: httpx.Client, status: int) -> None:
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
        httpx.Response(200, headers=HTML, text=LEARN_PAGE.partition("No mitigation")[0]),
    ],
    ids=["pdf", "no-content-type", "undecodable", "html-without-text", "blank-text", "cut-off"],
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
        ["https://example.com/hop", "https://learn.microsoft.com/final"],
    ],
    ids=["http-target", "http-hop", "other-host", "other-host-and-back"],
)
def test_unsafe_redirect_target_is_never_requested(client: httpx.Client, hops: list[str]) -> None:
    respx.get(URL).mock(return_value=_redirect(hops[0]))
    later = [respx.get(hop).mock(return_value=_redirect(hops[-1])) for hop in hops]
    with pytest.raises(FetchHttpError):
        fetch_page(client, SOURCE)
    assert not any(route.called for route in later)


@respx.mock
def test_endless_redirects_fail(client: httpx.Client) -> None:
    route = respx.get(URL).mock(return_value=_redirect(URL))
    with pytest.raises(FetchHttpError):
        fetch_page(client, SOURCE)
    assert route.call_count == fetch.MAX_REDIRECTS + 1
