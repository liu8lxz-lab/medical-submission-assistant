"""Author guideline helpers using only the Python standard library plus pypdf."""

from __future__ import annotations

import html
import io
import re
import urllib.parse
import urllib.request
from html.parser import HTMLParser

from pypdf import PdfReader


def guideline_candidates(journal_name: str) -> list[dict[str, str]]:
    query = journal_name.strip()
    if not query:
        return []
    encoded = urllib.parse.quote_plus(f"{query} author guidelines instructions for authors")
    return [
        {
            "label": "Google: author guidelines",
            "url": f"https://www.google.com/search?q={encoded}",
            "note": "打开后请确认是否为目标期刊的官方出版社或期刊页面。",
        },
        {
            "label": "Bing: instructions for authors",
            "url": f"https://www.bing.com/search?q={encoded}",
            "note": "备用搜索入口，适合核对同名期刊或分刊。",
        },
        {
            "label": "NLM Catalog",
            "url": f"https://www.ncbi.nlm.nih.gov/nlmcatalog/?term={urllib.parse.quote_plus(query)}",
            "note": "用于核对期刊全名、缩写和 ISSN。",
        },
    ]


def fetch_guideline_url(url: str, timeout: int = 12) -> str:
    if not url:
        return ""
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 manuscript-submission-assistant/1.0",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        content_type = response.headers.get("content-type", "")
        body = response.read(5_000_000)
    if "pdf" in content_type.lower() or url.lower().endswith(".pdf"):
        return extract_pdf_text(body)
    encoding = "utf-8"
    match = re.search(r"charset=([\w-]+)", content_type, flags=re.I)
    if match:
        encoding = match.group(1)
    text = body.decode(encoding, errors="replace")
    return html_to_text(text)


def extract_pdf_text(pdf_bytes: bytes) -> str:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    chunks = []
    for page in reader.pages[:25]:
        chunks.append(page.extract_text() or "")
    return "\n\n".join(chunk.strip() for chunk in chunks if chunk.strip())


def html_to_text(markup: str) -> str:
    parser = _TextHTMLParser()
    parser.feed(markup)
    text = parser.get_text()
    text = html.unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


class _TextHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs) -> None:  # type: ignore[no-untyped-def]
        if tag in {"script", "style", "noscript"}:
            self._skip += 1
        if tag in {"p", "div", "section", "article", "h1", "h2", "h3", "li", "br"}:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript"} and self._skip:
            self._skip -= 1
        if tag in {"p", "div", "section", "article", "h1", "h2", "h3", "li"}:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self._parts.append(data)

    def get_text(self) -> str:
        return "".join(self._parts)
