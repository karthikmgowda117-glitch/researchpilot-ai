"""SearchAgent: queries both Tavily web search and the arXiv Atom API."""
import asyncio
from dataclasses import dataclass, field
import inspect
import os
import re
from typing import Any, Callable, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
import xml.etree.ElementTree as ET

import httpx
from tavily import TavilyClient

from schemas.agent_outputs import SourceItem

ARXIV_API_URL = "https://export.arxiv.org/api/query"
ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}
_TRACKING_PARAM_PREFIXES = ("utm_", "fbclid", "gclid", "mc_cid", "mc_eid")


def normalize_source_url(url: Optional[str]) -> Optional[str]:
    """Return a canonical URL key for deduplication, or None if absent."""
    if not url or not isinstance(url, str):
        return None
    stripped = url.strip()
    if not stripped:
        return None

    parts = urlsplit(stripped)
    scheme = parts.scheme.lower() or "https"
    netloc = parts.netloc.lower()
    path = parts.path or ""

    if netloc in ("arxiv.org", "www.arxiv.org"):
        scheme = "https"
        netloc = "arxiv.org"
        path = re.sub(r"v\d+$", "", path)

    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")

    filtered_query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not any(k.lower().startswith(p) for p in _TRACKING_PARAM_PREFIXES)
    ]
    query_str = urlencode(filtered_query, doseq=True)
    return urlunsplit((scheme, netloc, path, query_str, ""))


def parse_arxiv_atom(xml_text: str) -> list[dict[str, Any]]:
    """Parse arXiv Atom XML feed into raw source metadata dictionaries."""
    root = ET.fromstring(xml_text)
    items: list[dict[str, Any]] = []
    for entry in root.findall("atom:entry", ATOM_NS):
        raw_title = entry.findtext("atom:title", default="", namespaces=ATOM_NS)
        title = " ".join(raw_title.split()) or None

        raw_summary = entry.findtext("atom:summary", default="", namespaces=ATOM_NS)
        snippet = " ".join(raw_summary.split()) or None

        url: Optional[str] = None
        for link in entry.findall("atom:link", ATOM_NS):
            if link.attrib.get("rel") == "alternate" and link.attrib.get("href"):
                url = link.attrib["href"].strip() or None
                break
        if not url:
            raw_id = entry.findtext("atom:id", default="", namespaces=ATOM_NS).strip()
            url = raw_id or None

        authors: list[str] = []
        for author in entry.findall("atom:author", ATOM_NS):
            name = author.findtext("atom:name", default="", namespaces=ATOM_NS).strip()
            if name:
                authors.append(name)

        published_raw = entry.findtext("atom:published", default="", namespaces=ATOM_NS).strip()
        published_date = published_raw or None

        items.append(
            {
                "type": "arxiv",
                "title": title,
                "url": url,
                "authors": authors or None,
                "published_date": published_date,
                "snippet": snippet,
            }
        )
    return items


@dataclass
class SearchBatchResult:
    sources: list[SourceItem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class SearchAgent:
    """Queries both Tavily and arXiv with timeouts, backoff, and URL deduplication."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        tavily_client: Any = None,
        *,
        timeout_seconds: float = 15.0,
        max_retries: int = 2,
        backoff_base: float = 0.5,
    ):
        self.api_key = api_key if api_key is not None else os.getenv("TAVILY_API_KEY")
        self.client = tavily_client
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.backoff_base = backoff_base

    def _get_tavily_client(self):
        if self.client is not None:
            return self.client
        api_key = self.api_key or os.getenv("TAVILY_API_KEY")
        if not api_key:
            raise RuntimeError("TAVILY_API_KEY is not configured")
        self.client = TavilyClient(api_key=api_key)
        return self.client

    async def _run_with_backoff(self, coro_factory: Callable[[], Any]) -> Any:
        last_exc: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            try:
                return await asyncio.wait_for(coro_factory(), timeout=self.timeout_seconds)
            except Exception as exc:
                last_exc = exc
                if attempt < self.max_retries and self.backoff_base > 0:
                    await asyncio.sleep(self.backoff_base * (2**attempt))
        assert last_exc is not None
        raise last_exc

    async def _search_tavily(self, query: str, max_results: int = 5) -> list[dict[str, Any]]:
        def _do_search():
            client = self._get_tavily_client()
            return client.search(query=query, search_depth="basic", max_results=max_results)

        response = await self._run_with_backoff(lambda: asyncio.to_thread(_do_search))
        results: list[dict[str, Any]] = []
        for r in (response or {}).get("results", []):
            results.append(
                {
                    "type": "web",
                    "title": r.get("title") or None,
                    "url": r.get("url") or None,
                    "authors": None,
                    "published_date": r.get("published_date") or None,
                    "snippet": r.get("content") or None,
                }
            )
        return results

    async def _search_arxiv(self, query: str, max_results: int = 5) -> list[dict[str, Any]]:
        async def _do_fetch():
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds,
                follow_redirects=True,
                headers={"User-Agent": "ResearchPilotAI/1.0"},
            ) as http_client:
                resp = await http_client.get(
                    ARXIV_API_URL,
                    params={
                        "search_query": f"all:{query}",
                        "start": 0,
                        "max_results": max_results,
                    },
                )
                resp.raise_for_status()
                return resp.text

        xml_text = await self._run_with_backoff(_do_fetch)
        return parse_arxiv_atom(xml_text)

    async def asearch_queries(
        self,
        queries: list[str],
        max_results: int = 5,
        on_warning: Optional[Callable[[str], Any]] = None,
    ) -> SearchBatchResult:
        """Query both Tavily and arXiv across all queries, deduplicate, and key as S1..Sn."""
        if not queries:
            raise ValueError("queries must not be empty")

        async def _emit_warning(msg: str):
            warnings.append(msg)
            if on_warning is not None:
                maybe_coro = on_warning(msg)
                if inspect.isawaitable(maybe_coro):
                    await maybe_coro

        raw_collected: list[dict[str, Any]] = []
        warnings: list[str] = []
        tavily_ok = 0
        arxiv_ok = 0
        tavily_errs: list[str] = []
        arxiv_errs: list[str] = []

        async def _search_one_query(q: str):
            return await asyncio.gather(
                self._search_tavily(q, max_results=max_results),
                self._search_arxiv(q, max_results=max_results),
                return_exceptions=True,
            )

        query_results = await asyncio.gather(*[_search_one_query(q) for q in queries])

        for tavily_res, arxiv_res in query_results:
            if isinstance(tavily_res, Exception):
                tavily_errs.append(str(tavily_res))
            else:
                tavily_ok += 1
                raw_collected.extend(tavily_res)

            if isinstance(arxiv_res, Exception):
                arxiv_errs.append(str(arxiv_res))
            else:
                arxiv_ok += 1
                raw_collected.extend(arxiv_res)

        if tavily_errs:
            await _emit_warning(
                f"Tavily search encountered {len(tavily_errs)} error(s): {tavily_errs[0]}"
            )
        if arxiv_errs:
            await _emit_warning(
                f"arXiv search encountered {len(arxiv_errs)} error(s): {arxiv_errs[0]}"
            )

        deduped: list[SourceItem] = []
        seen_norm_urls: set[str] = set()
        seen_exact_urls: set[str] = set()

        for raw in raw_collected:
            raw_url = raw.get("url")
            norm_url = normalize_source_url(raw_url)
            if norm_url:
                if norm_url in seen_norm_urls:
                    continue
                seen_norm_urls.add(norm_url)
            if raw_url:
                if raw_url in seen_exact_urls:
                    continue
                seen_exact_urls.add(raw_url)

            source_key = f"S{len(deduped) + 1}"
            deduped.append(
                SourceItem(
                    source_key=source_key,
                    type=raw["type"],
                    title=raw.get("title"),
                    url=raw_url,
                    authors=raw.get("authors"),
                    published_date=raw.get("published_date"),
                    snippet=raw.get("snippet"),
                )
            )

        both_failed = (tavily_ok == 0 and bool(tavily_errs)) and (
            arxiv_ok == 0 and bool(arxiv_errs)
        )
        if both_failed or (len(deduped) == 0 and (tavily_errs or arxiv_errs)):
            raise RuntimeError(
                "Search failed across providers with 0 usable sources. "
                f"Tavily errors: {tavily_errs}; arXiv errors: {arxiv_errs}"
            )

        return SearchBatchResult(sources=deduped, warnings=warnings)

    async def aexecute_search(self, query: str, max_results: int = 5) -> SearchBatchResult:
        """Convenience wrapper for a single query."""
        return await self.asearch_queries([query], max_results=max_results)

    def execute_search(self, query: str, max_results: int = 5) -> SearchBatchResult:
        """Synchronous wrapper for a single query."""
        return asyncio.run(self.aexecute_search(query, max_results=max_results))
