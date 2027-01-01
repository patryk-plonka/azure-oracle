"""Fetch one listed source and turn it into the text that is classified and quote-checked.

A page is fetched completely or the run fails: a later slice deletes records missing
from a fetch, so a partial page must never look like a complete one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from html.parser import HTMLParser

import httpx

from refresh.findings import PageText

MAX_RESPONSE_BYTES = 5_000_000
MAX_PAGE_CHARS = 400_000
FETCH_TIMEOUT = httpx.Timeout(30.0)
USER_AGENT = "azlimits-refresh/0.1"

_HTML = "text/html"
_TEXT_TYPES = frozenset({"text/plain", "text/markdown"})
_DROPPED = frozenset(
    {"script", "style", "noscript", "svg", "template", "nav", "header", "footer", "aside"}
)
_BLOCKS = frozenset(
    {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "br", "pre", "section"}
    | {"article", "table", "dd", "dt"}
)
_CELLS = frozenset({"td", "th"})
_WHITESPACE_RE = re.compile(r"\s+")


class FetchError(Exception):
    """The source could not be fetched as one complete, readable page."""


class FetchHttpError(FetchError):
    """A non-2xx answer, or a redirect that leaves https or the listed host."""


class FetchContentError(FetchError):
    """An unsupported content type, an undecodable body, or a page without text."""


class PageTooLargeError(FetchError):
    """The body or its text is over the limits."""


@dataclass(frozen=True)
class PageSource:
    """A source-list entry, detached from its database session."""

    url: str
    title: str
    source_type: str


@dataclass
class _OpenTableTag:
    tag: str  # "table", "tr" or "cell"
    cells: int = 0


class _TextExtractor(HTMLParser):
    """Collect the text inside ``root`` (the whole document when None), one line per block."""

    def __init__(self, root: str | None) -> None:
        super().__init__(convert_charrefs=True)
        self._root = root
        self._root_depth = 0 if root else 1
        self.root_seen = root is None
        self._dropped: list[str] = []
        self._tables: list[_OpenTableTag] = []
        self._pre_depth = 0
        self._line: list[str] = []
        self.lines: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == self._root:
            self._root_depth += 1
            self.root_seen = True
        elif tag in _DROPPED:
            self._dropped.append(tag)
        elif self._collecting:
            self._open(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag == self._root:
            self._break()
            self._root_depth = max(0, self._root_depth - 1)
        elif tag in _DROPPED:
            # Also closes dropped elements left open inside this one, so an unclosed <nav>
            # cannot swallow the rest of the page.
            if tag in self._dropped:
                while self._dropped.pop() != tag:
                    pass
        elif self._collecting:
            self._close(tag)

    def handle_data(self, data: str) -> None:
        if not self._collecting:
            return
        if not self._in_pre:
            self._line.append(_WHITESPACE_RE.sub(" ", data))
            return
        first, *rest = data.split("\n")
        self._line.append(first)
        for line in rest:
            self._end_line()
            self._line.append(line)

    def close(self) -> None:
        super().close()
        self._end_line()

    @property
    def _collecting(self) -> bool:
        return self._root_depth > 0 and not self._dropped

    @property
    def _in_cell(self) -> bool:
        return any(entry.tag == "cell" for entry in self._tables)

    @property
    def _in_pre(self) -> bool:
        # A table row is always one line, even when a cell contains <pre>.
        return self._pre_depth > 0 and not self._in_cell

    def _open(self, tag: str) -> None:
        if tag in _CELLS:
            self._open_cell()
            return
        if tag == "tr":
            self._leave_row()
        if tag in _BLOCKS:
            self._break()
        if tag in ("table", "tr"):
            self._tables.append(_OpenTableTag(tag))
        elif tag == "pre":
            self._pre_depth += 1

    def _close(self, tag: str) -> None:
        if tag in _CELLS:
            self._pop_table_tag("cell")
        elif tag in ("table", "tr"):
            self._pop_table_tag(tag)
        if tag in _BLOCKS:
            self._break()
        if tag == "pre":
            self._pre_depth = max(0, self._pre_depth - 1)

    def _open_cell(self) -> None:
        # </td> and <tr> are optional in HTML.
        if self._tables and self._tables[-1].tag == "cell":
            self._tables.pop()
        if not self._tables or self._tables[-1].tag != "tr":
            self._tables.append(_OpenTableTag("tr"))
        row = self._tables[-1]
        if row.cells:
            self._line.append(" | ")
        row.cells += 1
        self._tables.append(_OpenTableTag("cell"))

    def _leave_row(self) -> None:
        """Close the current row of the innermost table (``</tr>`` is optional in HTML)."""
        while self._tables and self._tables[-1].tag != "table":
            self._tables.pop()

    def _pop_table_tag(self, tag: str) -> None:
        if any(entry.tag == tag for entry in self._tables):
            while self._tables.pop().tag != tag:
                pass

    def _break(self) -> None:
        if self._in_cell:
            self._line.append(" ")
        else:
            self._end_line()

    def _end_line(self) -> None:
        text = "".join(self._line)
        self._line.clear()
        line = text.rstrip() if self._in_pre else " ".join(text.split())
        if line:
            self.lines.append(line)


def html_to_text(html: str) -> str:
    """Return the readable text of ``<main>``, else ``<body>``, else the whole document."""
    for root in ("main", "body", None):
        extractor = _TextExtractor(root)
        extractor.feed(html)
        extractor.close()
        if extractor.root_seen:
            break
    return "\n".join(extractor.lines)


def _check_redirects(response: httpx.Response, listed_url: str) -> None:
    if any(hop.url.scheme != "https" for hop in (*response.history, response)):
        raise FetchHttpError("The source redirected through a non-https URL.")
    if response.url.host != httpx.URL(listed_url).host:
        raise FetchHttpError("The source redirected to another host.")


def _read_body(response: httpx.Response) -> bytes:
    body = bytearray()
    for chunk in response.iter_bytes():
        body += chunk
        if len(body) > MAX_RESPONSE_BYTES:
            raise PageTooLargeError(f"The response is over {MAX_RESPONSE_BYTES} bytes.")
    return bytes(body)


def _decode(body: bytes, charset: str) -> str:
    try:
        return body.decode(charset)
    except (LookupError, UnicodeDecodeError) as error:
        raise FetchContentError("The response body could not be decoded.") from error


def fetch_page(client: httpx.Client, source: PageSource) -> PageText:
    """Fetch the source; ``PageText.url`` stays the listed URL even after a redirect."""
    with client.stream("GET", source.url, follow_redirects=True) as response:
        _check_redirects(response, source.url)
        if not response.is_success:
            raise FetchHttpError(f"The source answered HTTP {response.status_code}.")
        content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
        if content_type != _HTML and content_type not in _TEXT_TYPES:
            raise FetchContentError("The source is not an HTML, plain text or markdown page.")
        body = _decode(_read_body(response), response.charset_encoding or "utf-8")

    text = html_to_text(body) if content_type == _HTML else body
    if not text.strip():
        raise FetchContentError("The source has no readable text.")
    if len(text) > MAX_PAGE_CHARS:
        raise PageTooLargeError(f"The page text is over {MAX_PAGE_CHARS} characters.")
    return PageText(url=source.url, title=source.title, source_type=source.source_type, text=text)


def build_http_client() -> httpx.Client:
    """Return the production client; a proxy, if any, comes from the environment."""
    return httpx.Client(
        timeout=FETCH_TIMEOUT, headers={"User-Agent": USER_AGENT}, follow_redirects=True
    )
