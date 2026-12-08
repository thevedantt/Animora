"""PDF and web page sources: text extraction, the private-address guard, and the research prompt."""

import io
import urllib.error
from email.message import Message
from types import SimpleNamespace

import pytest

from app.pipeline.chain import _fill, source_block
from app.services import sources

LINE = "Retrieval augmented generation looks facts up before the model answers the question."


def make_pdf(lines: list[str]) -> bytes:
    """A small valid PDF with one page of text."""
    body = "BT /F1 12 Tf 72 720 Td 14 TL " + " ".join(f"({line}) '" for line in lines) + " ET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(body)} >>\nstream\n{body}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(out.tell())
        out.write(f"{i} 0 obj\n{obj}\nendobj\n".encode())
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode())
    return out.getvalue()


def test_pdf_text_reads_the_pages_and_names_the_source():
    title, text = sources.pdf_text(make_pdf([LINE] * 4), "rag_basics.pdf")
    assert title == "rag basics"
    assert "Retrieval augmented generation" in text


def test_pdf_errors_are_plain_messages():
    with pytest.raises(sources.SourceError, match="not a PDF"):
        sources.pdf_text(b"hello", "x.pdf")
    with pytest.raises(sources.SourceError, match="too little readable text"):
        sources.pdf_text(make_pdf(["Hi"]), "x.pdf")  # a scanned PDF has no text layer either


def test_html_text_prefers_the_article_and_drops_scripts_and_menus():
    html = f"""<html><head><title>RAG explained</title><script>var x = 1;</script></head>
    <body><nav>Home About Pricing</nav><article><h1>RAG</h1><p>{LINE}</p><p>{LINE}</p><p>{LINE}</p></article>
    <footer>Copyright</footer></body></html>"""
    title, text = sources.html_text(html)
    assert title == "RAG explained"
    assert LINE in text and "var x" not in text and "Pricing" not in text and "Copyright" not in text


@pytest.mark.parametrize("url", ["http://127.0.0.1/admin", "http://169.254.169.254/latest/meta-data", "http://10.0.0.5/",
                                 "http://localhost:8000/api", "http://[::1]/"])
def test_private_addresses_are_refused(url):
    with pytest.raises(sources.SourceError, match="private address"):
        sources.url_text(url)


def test_only_http_links():
    with pytest.raises(sources.SourceError, match="http"):
        sources._check_host("ftp://example.com/file")


def test_a_redirect_to_a_private_address_is_refused(monkeypatch):
    real_check = sources._check_host
    monkeypatch.setattr(sources, "_check_host", lambda url: None if "example.com" in url else real_check(url))
    headers = Message()
    headers["Location"] = "http://127.0.0.1/secret"

    def redirect(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 302, "Found", headers, None)

    monkeypatch.setattr(sources._opener, "open", redirect)
    with pytest.raises(sources.SourceError, match="private address"):
        sources._download("https://example.com/page")


def test_the_research_prompt_carries_the_source_only_for_documents():
    text = sources.stored("RAG basics", "rag.pdf", LINE * 3)
    doc = SimpleNamespace(source_mode="document", source_text=text)
    block = source_block(doc)
    assert "<source>" in block and LINE in block and "RAG basics (rag.pdf)" in block
    prompt = _fill("research", preamble="", topic="Explain: RAG basics", source=block)
    assert prompt.index("<source>") < prompt.index("<topic>")
    assert source_block(SimpleNamespace(source_mode="script", source_text="pasted script")) == ""
    assert sources.header(text) == "RAG basics (rag.pdf)"
