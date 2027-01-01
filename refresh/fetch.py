"""Fetch one listed source and turn it into the text that is classified and quote-checked.

A page is fetched completely or the run fails: a later slice deletes records missing
from a fetch, so a partial page must never look like a complete one.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import PurePosixPath

import httpx

from refresh.findings import PageText

MAX_RESPONSE_BYTES = 5_000_000
MAX_PAGE_CHARS = 400_000
FETCH_TIMEOUT = httpx.Timeout(30.0)
MAX_REDIRECTS = 10
USER_AGENT = "azlimits-refresh/0.1"

_HTML = "text/html"
_TEXT_TYPES = frozenset({"text/plain", "text/markdown"})
_DROPPED = frozenset(
    {"script", "style", "noscript", "svg", "template", "nav", "header", "footer", "aside"}
)
_BLOCKS = frozenset(
    {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "br", "pre", "section"}
    | {"article", "table", "dd", "dt", "dl", "ul", "ol", "hr", "blockquote", "address"}
    | {"details", "summary", "figure", "figcaption", "caption", "form", "fieldset", "legend"}
    | {"option"}
)
_CELLS = frozenset({"td", "th"})
_WHITESPACE_RE = re.compile(r"\s+")


class FetchError(Exception):
    """The source could not be fetched as one complete, readable page."""


class FetchHttpError(FetchError):
    """An answer other than 200, or a redirect that leaves https or the listed host."""


class FetchContentError(FetchError):
    """An unsupported content type, an undecodable or cut-off body, or a page without text."""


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


def _image_text(attrs: list[tuple[str, str | None]]) -> str:
    """Describe an image: its alternative text, else its file name without extension."""
    values = dict(attrs)
    source = (values.get("src") or "").partition("?")[0]
    name = "" if source.startswith("data:") else PurePosixPath(source).stem
    return (values.get("alt") or "").strip() or name or "image"


class _TextExtractor(HTMLParser):
    """Collect the text inside ``root``, one line per block."""

    def __init__(self, root: str) -> None:
        super().__init__(convert_charrefs=True)
        self._root = root
        self._root_depth = 0
        self.root_seen = False
        self._text_swallowed = False
        self._dropped: list[str] = []
        self._tables: list[_OpenTableTag] = []
        self._pre_depth = 0
        self._superscript_depth = 0
        self._line: list[str] = []
        self.lines: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == self._root:
            self._root_depth += 1
            self.root_seen = True
        elif tag in _DROPPED:
            self._dropped.append(tag)
        elif self._collecting:
            self._open(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if tag == self._root:
            self._break()
            self._root_depth = max(0, self._root_depth - 1)
            # A dropped element that is still open hid everything after it.
            self._text_swallowed = self._text_swallowed or bool(self._dropped)
        elif tag in _DROPPED:
            # Also closes dropped elements left open inside this one.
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
    def complete(self) -> bool:
        """True when the root was found, was closed, and no unclosed element hid its text."""
        return self.root_seen and self._root_depth == 0 and not self._text_swallowed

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

    def _open(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _CELLS:
            self._open_cell()
            return
        if tag == "sup":
            # A footnote number must not run into the value before it: 800<sup>2</sup> is not 8002.
            self._line.append(" [")
            self._superscript_depth += 1
        elif tag == "img" and self._in_cell:
            # Support tables mark a cell with nothing but an icon.
            self._line.append(f" {_image_text(attrs)} ")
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
        elif tag == "sup" and self._superscript_depth:
            self._line.append("]")
            self._superscript_depth -= 1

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
    """Return the readable text of ``<main>``, else ``<body>``.

    Raises ``FetchContentError`` when that element is missing or never closes, or when an
    unclosed element hides part of it: the page was cut off, or would be read only in part.
    """
    for root in ("main", "body"):
        extractor = _TextExtractor(root)
        extractor.feed(html)
        extractor.close()
        if extractor.root_seen:
            break
    if not extractor.complete:
        raise FetchContentError("The page is incomplete.")
    return "\n".join(extractor.lines)


@contextmanager
def _final_response(client: httpx.Client, listed_url: str) -> Iterator[httpx.Response]:
    """Follow redirects one by one, so a target that is not allowed is never requested."""
    request = client.build_request("GET", listed_url)
    listed_host = request.url.host
    for _ in range(MAX_REDIRECTS + 1):
        if request.url.scheme != "https":
            raise FetchHttpError("The source redirected through a non-https URL.")
        if request.url.host != listed_host:
            raise FetchHttpError("The source redirected to another host.")
        with closing(client.send(request, stream=True, follow_redirects=False)) as response:
            if response.next_request is None:
                yield response
                return
            request = response.next_request
    raise FetchHttpError("The source redirected too many times.")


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
    with _final_response(client, source.url) as response:
        # 202 and 206 also count as success, but announce a page that is not (all) there.
        if response.status_code != httpx.codes.OK:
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
    return httpx.Client(timeout=FETCH_TIMEOUT, headers={"User-Agent": USER_AGENT})
