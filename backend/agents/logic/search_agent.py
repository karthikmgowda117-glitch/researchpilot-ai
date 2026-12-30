"""SearchAgent: queries both Tavily web search and the arXiv Atom API."""
import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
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
OPENALEX_API_URL = "https://api.openalex.org/works"
ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}
_TRACKING_PARAM_PREFIXES = ("utm_", "fbclid", "gclid", "mc_cid", "mc_eid")
RECENT_YEARS_WINDOW = 2
MAX_PAPER_EXTRACT_CHARS = 3500


def _recent_cutoff_dt(years: int = RECENT_YEARS_WINDOW) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=365 * years)


def _is_within_recent_years(published_date: Optional[str], years: int = RECENT_YEARS_WINDOW) -> bool:
    """Return True if published_date is missing/unparseable or within the last `years` years."""
    if not published_date or not isinstance(published_date, str):
        return True
    raw = published_date.strip()
    if not raw:
        return True
    cutoff = _recent_cutoff_dt(years)
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d", "%Y/%m/%d", "%Y"):
        try:
            candidate = raw[:19] + "Z" if (fmt.endswith("Z") and len(raw) >= 19 and raw.endswith("Z")) else raw
            dt = datetime.strptime(candidate, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt >= cutoff
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt >= cutoff
    except ValueError:
        return True


def _extract_arxiv_pdf_url(url: Optional[str]) -> Optional[str]:
    if not url:
        return None
    match = re.search(r"arxiv\.org/(?:abs|pdf)/([^?#]+?)(?:\.pdf)?$", url.strip(), re.IGNORECASE)
    if not match:
        return None
    arxiv_id = match.group(1).strip("/")
    return f"https://arxiv.org/pdf/{arxiv_id}.pdf"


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
        cutoff_str = _recent_cutoff_dt().strftime("%Y-%m-%d")

        def _do_search():
            client = self._get_tavily_client()
            sig = inspect.signature(client.search)
            params = sig.parameters
            accepts_kwargs = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
            kwargs: dict[str, Any] = {
                "query": query,
                "search_depth": "advanced" if (accepts_kwargs or "include_raw_content" in params) else "basic",
                "max_results": max_results,
            }
            if accepts_kwargs or "start_date" in params:
                kwargs["start_date"] = cutoff_str
            if accepts_kwargs or "include_raw_content" in params:
                kwargs["include_raw_content"] = "text"
            return client.search(**kwargs)

        response = await self._run_with_backoff(lambda: asyncio.to_thread(_do_search))
        results: list[dict[str, Any]] = []
        for r in (response or {}).get("results", []):
            published_date = r.get("published_date") or None
            if not _is_within_recent_years(published_date):
                continue
            raw_content = (r.get("raw_content") or "").strip()
            snippet_content = (r.get("content") or "").strip()
            combined_snippet = (
                f"{snippet_content}\n\n[Article Extract]\n{raw_content[:MAX_PAPER_EXTRACT_CHARS]}"
                if raw_content and raw_content != snippet_content
                else (snippet_content or raw_content[:MAX_PAPER_EXTRACT_CHARS] or None)
            )
            results.append(
                {
                    "type": "web",
                    "title": r.get("title") or None,
                    "url": r.get("url") or None,
                    "authors": None,
                    "published_date": published_date,
                    "snippet": combined_snippet[:MAX_PAPER_EXTRACT_CHARS] if combined_snippet else None,
                }
            )
        return results

    async def _enrich_arxiv_full_text(self, items: list[dict[str, Any]]) -> None:
        """Fetch full paper PDFs for top arXiv hits concurrently (best-effort, fast timeout)."""
        async def _enrich_one(item: dict[str, Any]) -> None:
            pdf_url = _extract_arxiv_pdf_url(item.get("url"))
            if not pdf_url:
                return
            try:
                async with httpx.AsyncClient(
                    timeout=3.0,
                    follow_redirects=True,
                    headers={"User-Agent": "ResearchPilotAI/1.0"},
                ) as http_client:
                    resp = await http_client.get(pdf_url)
                if resp.status_code >= 400 or not resp.content.startswith(b"%PDF"):
                    return
                import pymupdf  # type: ignore

                doc = pymupdf.open(stream=resp.content, filetype="pdf")
                pages: list[str] = []
                for page in doc[:4]:
                    txt = (page.get_text("text") or "").strip()
                    if txt:
                        pages.append(txt)
                    if sum(len(p) for p in pages) >= MAX_PAPER_EXTRACT_CHARS:
                        break
                doc.close()
                full_extract = "\n".join(pages).strip()
                if full_extract:
                    abstract = (item.get("snippet") or "").strip()
                    combined = (
                        f"[Abstract]\n{abstract}\n\n[Full Paper Extract]\n{full_extract}"
                        if abstract
                        else full_extract
                    )
                    item["snippet"] = combined[:MAX_PAPER_EXTRACT_CHARS]
            except Exception:
                return

        await asyncio.gather(*[_enrich_one(item) for item in items[:3]])

    async def _search_arxiv(self, query: str, max_results: int = 5) -> list[dict[str, Any]]:
        now_utc = datetime.now(timezone.utc)
        cutoff_utc = _recent_cutoff_dt()
        date_filter = f"submittedDate:[{cutoff_utc.strftime('%Y%m%d0000')} TO {now_utc.strftime('%Y%m%d2359')}]"

        async def _do_fetch():
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds,
                follow_redirects=True,
                headers={"User-Agent": "ResearchPilotAI/1.0"},
            ) as http_client:
                resp = await http_client.get(
                    ARXIV_API_URL,
                    params={
                        "search_query": f"all:({query}) AND {date_filter}",
                        "start": 0,
                        "max_results": max_results,
                        "sortBy": "submittedDate",
                        "sortOrder": "descending",
                    },
                )
                resp.raise_for_status()
                return resp.text

        xml_text = await self._run_with_backoff(_do_fetch)
        parsed = [
            item
            for item in parse_arxiv_atom(xml_text)
            if _is_within_recent_years(item.get("published_date"))
        ]
        if parsed:
            await self._enrich_arxiv_full_text(parsed)
        return parsed

    @staticmethod
    def _reconstruct_openalex_abstract(inverted_index: Optional[dict[str, list[int]]]) -> str:
        if not inverted_index or not isinstance(inverted_index, dict):
            return ""
        positions: list[tuple[int, str]] = []
        for word, idxs in inverted_index.items():
            if not isinstance(idxs, list):
                continue
            for pos in idxs:
                positions.append((pos, word))
        positions.sort(key=lambda pair: pair[0])
        return " ".join(word for _, word in positions)

    async def _search_openalex(self, query: str, max_results: int = 3) -> list[dict[str, Any]]:
        """Best-effort search of peer-reviewed papers (IEEE, ACM, Springer, etc.) from past 2 years."""
        cutoff_str = _recent_cutoff_dt().strftime("%Y-%m-%d")
        try:
            async with httpx.AsyncClient(
                timeout=min(self.timeout_seconds, 8.0),
                follow_redirects=True,
                headers={"User-Agent": "ResearchPilotAI/1.0 (mailto:researchpilot@example.com)"},
            ) as http_client:
                resp = await http_client.get(
                    OPENALEX_API_URL,
                    params={
                        "search": query,
                        "filter": f"from_publication_date:{cutoff_str},has_abstract:true",
                        "sort": "relevance_score:desc",
                        "per-page": max_results,
                    },
                )
                if hasattr(resp, "raise_for_status"):
                    resp.raise_for_status()
                if not hasattr(resp, "json"):
                    return []
                payload = resp.json()
        except Exception:
            return []

        results: list[dict[str, Any]] = []
        for work in (payload or {}).get("results", []):
            title = (work.get("title") or "").strip() or None
            pub_date = (work.get("publication_date") or "").strip() or None
            if not _is_within_recent_years(pub_date):
                continue
            primary = work.get("primary_location") or {}
            source_info = primary.get("source") or {}
            venue = (source_info.get("display_name") or "").strip()
            url = (
                primary.get("landing_page_url")
                or (work.get("open_access") or {}).get("oa_url")
                or work.get("doi")
                or work.get("id")
            )
            authors = [
                a.get("author", {}).get("display_name", "").strip()
                for a in (work.get("authorships") or [])[:5]
                if a.get("author", {}).get("display_name")
            ]
            abstract = self._reconstruct_openalex_abstract(work.get("abstract_inverted_index")).strip()
            if not abstract:
                continue
            snippet = f"[Venue: {venue}]\n[Abstract] {abstract}" if venue else f"[Abstract] {abstract}"
            results.append(
                {
                    "type": "web",
                    "title": title,
                    "url": url,
                    "authors": authors or None,
                    "published_date": pub_date,
                    "snippet": snippet[:MAX_PAPER_EXTRACT_CHARS],
                }
            )
        return results

    async def asearch_queries(
        self,
        queries: list[str],
        max_results: int = 3,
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
                self._search_openalex(q, max_results=max_results),
                return_exceptions=True,
            )

        query_results = await asyncio.gather(*[_search_one_query(q) for q in queries])

        for tavily_res, arxiv_res, openalex_res in query_results:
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

            if isinstance(openalex_res, list):
                raw_collected.extend(openalex_res)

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
