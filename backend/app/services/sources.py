"""Source documents: the text of a PDF or a web page, which the research step uses instead of its own memory.

The text is stored on the project (source_mode "document", source_text); its first line names the source.
"""

from __future__ import annotations

import io
import ipaddress
import re
import socket
import urllib.error
import urllib.request
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

MAX_PDF_BYTES = 15 * 1024 * 1024
MAX_PAGE_BYTES = 5 * 1024 * 1024
MAX_SOURCE_CHARS = 60_000  # what is stored; the research prompt reads at most PROMPT_SOURCE_CHARS of it
PROMPT_SOURCE_CHARS = 40_000
MIN_SOURCE_CHARS = 200
FETCH_TIMEOUT = 15
MAX_REDIRECTS = 4
USER_AGENT = "AnimoraBot/1.0 (+explainer videos)"


class SourceError(ValueError):
    """The source can't be used; the message is shown to the user."""


def _clean(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _usable(text: str) -> str:
    text = _clean(text)
    if len(text) < MIN_SOURCE_CHARS:
        raise SourceError("There is too little readable text in this source. Scanned PDFs (images of pages) can't be read yet.")
    return text[:MAX_SOURCE_CHARS]


# PDF -------------------------------------------------------------------------------------------------

def pdf_text(data: bytes, filename: str = "document.pdf") -> tuple[str, str]:
    """(title, text) of a PDF."""
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    if len(data) > MAX_PDF_BYTES:
        raise SourceError("The PDF is larger than 15 MB.")
    if not data.startswith(b"%PDF"):
        raise SourceError("That file is not a PDF.")
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise SourceError("The PDF is password protected.")
        pages, size = [], 0
        for page in reader.pages:
            text = page.extract_text() or ""
            pages.append(text)
            size += len(text)
            if size > MAX_SOURCE_CHARS:
                break
        meta_title = (reader.metadata.title if reader.metadata else None) or ""
    except SourceError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError) as exc:
        raise SourceError("This PDF couldn't be read. It may be damaged.") from exc
    title = meta_title.strip() or re.sub(r"\.pdf$", "", filename, flags=re.I).replace("_", " ").strip() or "PDF"
    return title[:200], _usable("\n\n".join(pages))


# Web page --------------------------------------------------------------------------------------------

def _check_host(url: str) -> None:
    """Only public http(s) hosts: no localhost, private networks or cloud metadata addresses (SSRF)."""
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise SourceError("Use a link that starts with http:// or https://.")
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise SourceError("That website couldn't be found.") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if not ip.is_global or ip.is_multicast:
            raise SourceError("That link points to a private address, which can't be read.")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # every hop is checked by fetch_url instead
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def _download(url: str) -> tuple[str, bytes, str]:
    """(final url, body, content type), following redirects only to public hosts."""
    for _ in range(MAX_REDIRECTS + 1):
        _check_host(url)
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/pdf;q=0.9,*/*;q=0.5"})
        try:
            response = _opener.open(request, timeout=FETCH_TIMEOUT)
        except urllib.error.HTTPError as exc:
            if exc.code in (301, 302, 303, 307, 308) and exc.headers.get("Location"):
                url = urljoin(url, exc.headers["Location"])
                continue
            raise SourceError(f"The website answered with an error (HTTP {exc.code}).") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise SourceError("The website couldn't be reached.") from exc
        with response:
            body = response.read(MAX_PAGE_BYTES + 1)
            if len(body) > MAX_PAGE_BYTES:
                raise SourceError("That page is larger than 5 MB.")
            return url, body, response.headers.get("Content-Type", "")
    raise SourceError("The link redirects too many times.")


class _PageText(HTMLParser):
    """Visible text of an HTML page, preferring <article>/<main> when the page has one."""

    SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header", "aside", "form", "template", "iframe"}
    BLOCK = {"p", "div", "section", "article", "main", "li", "br", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.main = 0
        self.title = ""
        self.in_title = False
        self.all: list[str] = []
        self.main_text: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in ("article", "main"):
            self.main += 1
        elif tag == "title":
            self.in_title = True
        if tag in self.BLOCK:
            self._add("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in ("article", "main"):
            self.main = max(0, self.main - 1)
        elif tag == "title":
            self.in_title = False
        if tag in self.BLOCK:
            self._add("\n")

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        elif not self.skip:
            self._add(data)

    def _add(self, text: str):
        self.all.append(text)
        if self.main:
            self.main_text.append(text)


def html_text(html: str) -> tuple[str, str]:
    """(title, text) of an HTML page."""
    parser = _PageText()
    parser.feed(html)
    parser.close()
    main, everything = _clean("".join(parser.main_text)), _clean("".join(parser.all))
    text = main if len(main) >= MIN_SOURCE_CHARS else everything
    return _clean(parser.title)[:200], text


def url_text(url: str) -> tuple[str, str]:
    """(title, text) of a web page or an online PDF."""
    url = url.strip()
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    final, body, content_type = _download(url)
    if "pdf" in content_type.lower() or body.startswith(b"%PDF"):
        return pdf_text(body, urlparse(final).path.rsplit("/", 1)[-1] or "document.pdf")
    if content_type and not re.search(r"text/|html|xml", content_type, re.I):
        raise SourceError("That link is not a web page or a PDF.")
    charset = re.search(r"charset=([\w-]+)", content_type)
    try:
        html = body.decode(charset.group(1) if charset else "utf-8", errors="replace")
    except LookupError:
        html = body.decode("utf-8", errors="replace")
    title, text = html_text(html)
    return title or urlparse(final).hostname or "Web page", _usable(text)


# Stored form -----------------------------------------------------------------------------------------

def stored(title: str, origin: str, text: str) -> str:
    """What goes into project.source_text: a header line naming the source, then the text."""
    return f"Source: {title} ({origin})\n\n{text}"


def header(source_text: str) -> str:
    """The 'Source: ...' line of a stored source, or ''."""
    first = source_text.split("\n", 1)[0]
    return first[len("Source: "):] if first.startswith("Source: ") else ""


def for_prompt(source_text: str) -> str:
    return source_text[:PROMPT_SOURCE_CHARS]
