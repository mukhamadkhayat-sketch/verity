"""Sources: fetch new research from arXiv (no key) and RSS feeds.

Design: every fetch is best-effort. A failed fetch is recorded by the
caller in the trace and the run continues with whatever was retrieved —
never a crash (Reliability rubric). Retries are simple and bounded.
"""

from __future__ import annotations

import hashlib
import os
import ssl
import time
import urllib.parse
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import feedparser
import httpx

ARXIV_API = "https://export.arxiv.org/api/query"
ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}

MAX_RETRIES = 2
RETRY_BACKOFF_SECONDS = 2.0


def _proxy_from_env() -> str | None:
    """Egress proxy from the environment, if one is configured."""
    return os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or None


def _verify_path() -> ssl.SSLContext | bool:
    """TLS verification context.

    httpx/certifi ignores the SSL_CERT_FILE env var, but this VM's
    egress proxy intercepts TLS with a CA that lives in that bundle
    (also honoured by curl/git). Prefer it when set and present;
    otherwise prefer the system bundle; otherwise fall back to
    httpx's default (certifi). Verification is never disabled.
    """
    for candidate in (
        os.environ.get("SSL_CERT_FILE"),
        "/etc/ssl/certs/ca-certificates.crt",
    ):
        if candidate and Path(candidate).exists():
            return ssl.create_default_context(cafile=candidate)
    return True


def _make_client(timeout: float) -> httpx.Client:
    """Build an HTTP client that honours the egress proxy but does NOT
    let httpx parse the environment's NO_PROXY list.

    Why: httpx 0.29.0 crashes (InvalidURL: Invalid port) on bracketed
    IPv6 entries such as `[::1]` in NO_PROXY. Passing the proxy
    explicitly with trust_env=False avoids that parse entirely while
    still routing through the configured proxy.
    """
    return httpx.Client(
        timeout=timeout, follow_redirects=True,
        trust_env=False, proxy=_proxy_from_env(), verify=_verify_path(),
    )


@dataclass
class Paper:
    """One fetched research item, from arXiv or an RSS feed."""

    source_id: str  # arXiv id, or feed URL + entry id
    title: str
    authors: list[str] = field(default_factory=list)
    abstract: str = ""
    url: str = ""
    published: str = ""
    origin: str = "arxiv"  # "arxiv" or "rss"

    @property
    def content_hash(self) -> str:
        """Stable hash of the identifying content, used for dedupe."""
        payload = f"{self.source_id}\n{self.title}\n{self.abstract}".encode("utf-8")
        return hashlib.sha256(payload).hexdigest()


def _http_get_with_retry(client: httpx.Client, url: str, params: dict | None = None) -> httpx.Response:
    """GET with a small bounded retry on transient errors."""
    last_error: Exception | None = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            response = client.get(url, params=params)
            response.raise_for_status()
            return response
        except (httpx.HTTPError, httpx.TimeoutException) as exc:
            last_error = exc
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_BACKOFF_SECONDS * (attempt + 1))
    assert last_error is not None
    raise last_error


def fetch_arxiv(query: str, max_results: int = 3, timeout: float = 30.0) -> list[Paper]:
    """Search arXiv via its public API (no key required)."""
    params = {
        "search_query": f'all:"{query}"',
        "start": 0,
        "max_results": max_results,
        "sortBy": "submittedDate",
        "sortOrder": "descending",
    }
    with _make_client(timeout) as client:
        response = _http_get_with_retry(client, ARXIV_API, params=params)
    root = ET.fromstring(response.text)
    papers: list[Paper] = []
    for entry in root.findall("atom:entry", ATOM_NS):
        arxiv_id = entry.findtext("atom:id", "", ATOM_NS) or ""
        short_id = arxiv_id.rsplit("/", 1)[-1]
        authors = [
            a.findtext("atom:name", "", ATOM_NS) or ""
            for a in entry.findall("atom:author", ATOM_NS)
        ]
        summary = entry.findtext("atom:summary", "", ATOM_NS) or ""
        papers.append(
            Paper(
                source_id=f"arxiv:{short_id}",
                title=" ".join((entry.findtext("atom:title", "", ATOM_NS) or "").split()),
                authors=[a for a in authors if a],
                abstract=" ".join(summary.split()),
                url=arxiv_id,
                published=entry.findtext("atom:published", "", ATOM_NS) or "",
                origin="arxiv",
            )
        )
    return papers


def fetch_rss(feed_url: str, max_entries: int = 5, timeout: float = 30.0) -> list[Paper]:
    """Fetch one RSS/Atom feed via feedparser (network fetch via httpx)."""
    with _make_client(timeout) as client:
        response = _http_get_with_retry(client, feed_url)
    parsed = feedparser.parse(response.content)
    papers: list[Paper] = []
    for entry in parsed.entries[:max_entries]:
        entry_id = getattr(entry, "id", "") or getattr(entry, "link", "")
        abstract = getattr(entry, "summary", "") or getattr(entry, "description", "")
        # Strip trivial HTML tags from feed summaries.
        abstract = " ".join(_strip_tags(abstract).split())
        papers.append(
            Paper(
                source_id=f"rss:{hashlib.sha256(entry_id.encode()).hexdigest()[:16]}",
                title=" ".join(getattr(entry, "title", "").split()),
                authors=[a.name for a in getattr(entry, "authors", []) if getattr(a, "name", "")],
                abstract=abstract,
                url=getattr(entry, "link", ""),
                published=getattr(entry, "published", ""),
                origin="rss",
            )
        )
    return papers


def _strip_tags(text: str) -> str:
    out: list[str] = []
    in_tag = False
    for ch in text:
        if ch == "<":
            in_tag = True
        elif ch == ">":
            in_tag = False
        elif not in_tag:
            out.append(ch)
    return "".join(out)


def search_topic(query: str, rss_feeds: list[str], max_papers: int = 3, timeout: float = 30.0) -> tuple[list[Paper], list[str]]:
    """Fetch arXiv + RSS for one topic. Returns (papers, error messages).

    Fetch failures are returned as error strings, not raised — the loop
    records them in the trace and continues with what it has.
    """
    papers: list[Paper] = []
    errors: list[str] = []
    try:
        papers.extend(fetch_arxiv(query, max_results=max_papers, timeout=timeout))
    except Exception as exc:  # noqa: BLE001 - best-effort fetch
        errors.append(f"arxiv: {type(exc).__name__}: {exc}")
    for feed_url in rss_feeds:
        try:
            papers.extend(fetch_rss(feed_url, max_entries=max_papers, timeout=timeout))
        except Exception as exc:  # noqa: BLE001 - best-effort fetch
            errors.append(f"rss {feed_url}: {type(exc).__name__}: {exc}")
    # Dedupe by source_id, keep first occurrence.
    seen: set[str] = set()
    unique: list[Paper] = []
    for paper in papers:
        if paper.source_id not in seen:
            seen.add(paper.source_id)
            unique.append(paper)
    return unique[: max_papers * 2], errors
