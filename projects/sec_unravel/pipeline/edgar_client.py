"""Rate-limited SEC EDGAR client with lossless HTML, plain-text, and PDF readers.

This module enforces compliant User-Agent headers, request pacing, retries, and
lossless document extraction without arbitrary character truncation.
"""

import re
import html
import json
import time
import logging
import urllib.error
import urllib.parse
import urllib.request
from io import BytesIO

import pypdf

from .config_loader import EdgarConfig


logger = logging.getLogger("sec_unravel.edgar")


def clean_html(raw_html: str) -> str:
    """Convert raw EDGAR HTML markup into clean line-structured plain text."""
    no_script = re.sub(
        r"<(script|style|ix:hidden)[^>]*>.*?</\1>",
        " ",
        raw_html,
        flags=re.IGNORECASE | re.DOTALL,
    )
    with_breaks = re.sub(
        r"</?(p|div|br|tr|li|h[1-6]|table|section)[^>]*>",
        "\n",
        no_script,
        flags=re.IGNORECASE,
    )
    with_tabs = re.sub(r"</?(td|th)[^>]*>", " | ", with_breaks, flags=re.IGNORECASE)
    plain = re.sub(r"<[^>]+>", " ", with_tabs)
    unescaped = html.unescape(plain)

    cleaned_lines = []
    for line in unescaped.splitlines():
        compact = re.sub(r"[ \t\xa0]+", " ", line).strip()
        compact = re.sub(r"^(\|\s*)+|(\s*\|)+$", "", compact).strip()
        if compact:
            cleaned_lines.append(compact)
    return "\n".join(cleaned_lines)


def extract_pdf(raw_bytes: bytes) -> str:
    """Extract lossless plain text from all pages of an EDGAR PDF document."""
    reader = pypdf.PdfReader(BytesIO(raw_bytes))
    pages = [(page.extract_text() or "").strip() for page in reader.pages]
    return "\n\n".join(pg for pg in pages if pg)


class EdgarClient:
    """This class wraps polite HTTP access and lossless document reading on SEC EDGAR."""

    def __init__(self, edgar_spec: EdgarConfig) -> None:
        """Initialize the EDGAR client with endpoint and retry settings."""
        self.spec = edgar_spec
        self._last_ts = 0.0

    def _pace(self) -> None:
        """Sleep as needed to stay well within SEC EDGAR fair-access limits."""
        now = time.monotonic()
        wait = self.spec.request_delay_sec - (now - self._last_ts)
        if wait > 0.0:
            time.sleep(wait)
        self._last_ts = time.monotonic()

    def fetch_bytes(self, url: str) -> bytes:
        """Fetch raw bytes from an EDGAR URL with retry on transient errors."""
        last_err: Exception | None = None
        for attempt in range(1, self.spec.max_retries + 1):
            self._pace()
            req = urllib.request.Request(
                url,
                headers={"User-Agent": self.spec.user_agent},
            )
            try:
                with urllib.request.urlopen(req, timeout=self.spec.timeout_sec) as resp:
                    return resp.read()
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                last_err = exc
                logger.warning(
                    "EDGAR fetch attempt %d/%d failed for %s: %s",
                    attempt,
                    self.spec.max_retries,
                    url,
                    exc,
                )
                time.sleep(min(2.0 * attempt, 6.0))
        raise RuntimeError(f"EDGAR request failed after retries: {url}") from last_err

    def fetch_json(self, url: str) -> dict:
        """Fetch and decode a JSON document from SEC EDGAR."""
        raw = self.fetch_bytes(url)
        return json.loads(raw.decode("utf-8", errors="replace"))

    def search_efts(
        self,
        query: str,
        start_date: str,
        end_date: str,
        forms: str = "UPLOAD",
        offset: int = 0,
    ) -> list[dict]:
        """Query SEC EDGAR EFTS full-text search and return raw hit entries."""
        params = urllib.parse.urlencode(
            {
                "forms": forms,
                "dateRange": "custom",
                "startdt": start_date,
                "enddt": end_date,
                "q": query,
                "from": str(offset),
                "size": str(self.spec.efts_page_size),
            }
        )
        data = self.fetch_json(f"{self.spec.efts_url}?{params}")
        return data.get("hits", {}).get("hits", [])

    def fetch_submissions(self, cik: str) -> dict:
        """Fetch the recent submissions metadata JSON for a 10-digit CIK."""
        cik_padded = str(int(cik)).zfill(10)
        url = self.spec.submissions_url.format(cik=cik_padded)
        return self.fetch_json(url)

    def read_accession(
        self,
        cik_int: int,
        adsh: str,
        primary_doc: str = "",
    ) -> tuple[str, str]:
        """Read full lossless plain text for an EDGAR UPLOAD or CORRESP accession."""
        nodash = adsh.replace("-", "")
        dir_url = f"{self.spec.archive_base}/{cik_int}/{nodash}"
        idx = self.fetch_json(f"{dir_url}/index.json")
        items = idx.get("directory", {}).get("item", [])
        names = [str(it.get("name", "")) for it in items]

        # Prefer plain text or HTML over PDF to preserve tables and avoid OCR loss.
        chosen = ""
        for ext in (".txt", ".htm", ".html"):
            for name in names:
                low = name.lower()
                skip_idx = low.endswith("-index.htm") or name == f"{adsh}.txt"
                if low.endswith(ext) and not skip_idx:
                    chosen = name
                    break
            if chosen:
                break

        if not chosen and primary_doc:
            chosen = primary_doc
        if not chosen:
            for name in names:
                if name.lower().endswith(".pdf"):
                    chosen = name
                    break
        if not chosen:
            return "", ""

        doc_url = f"{dir_url}/{chosen}"
        return self.read_url(doc_url), doc_url

    def read_url(self, doc_url: str) -> str:
        """Download and convert an EDGAR text, HTML, or PDF URL into plain text."""
        raw = self.fetch_bytes(doc_url)
        low = doc_url.lower()
        if low.endswith(".pdf"):
            return extract_pdf(raw)

        decoded = raw.decode("utf-8", errors="replace")
        if low.endswith((".htm", ".html")):
            return clean_html(decoded)
        return decoded.strip()
