"""Read-only Async Sitemap Crawler, HTML Metadata/Markdown Extractor & PageSpeed/CrUX Connector."""

from __future__ import annotations

import asyncio
from io import BytesIO
import json
import re
import time
from typing import Any, Literal
from urllib.parse import urljoin, urlparse
import xml.etree.ElementTree as ET

import httpx
from bs4 import BeautifulSoup

from src.clients.base import BaseConnector
from src.core.exceptions import ConnectorRetryableError
from src.models.common import ConnectorName, HealthCheckResult
from src.models.connectors import CoreWebVitalsRecord, PageMetadataRecord
from src.utils.net_safety import assert_safe_public_http_url

PSI_ENDPOINT = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
PUBMED_EFETCH_ENDPOINT = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
EUROPEPMC_SEARCH_ENDPOINT = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
_PUBMED_URL_RE = re.compile(
    r"^/(?:pubmed/)?(\d{4,12})(?:/.*)?$",
    re.IGNORECASE,
)
_COOKIE_WALL_MARKERS: tuple[str, ...] = (
    "cookies must be enabled",
    "enable cookies for",
    "please enable cookies",
    "javascript is disabled",
)


def _extract_pubmed_pmid(url: str) -> str | None:
    parsed = urlparse((url or "").strip())
    host = (parsed.hostname or "").lower().removeprefix("www.")
    if host not in ("pubmed.ncbi.nlm.nih.gov", "ncbi.nlm.nih.gov"):
        return None
    if host == "ncbi.nlm.nih.gov" and not parsed.path.lower().startswith("/pubmed/"):
        return None
    match = _PUBMED_URL_RE.match(parsed.path or "")
    return match.group(1) if match else None


def _is_cookie_or_bot_wall(text: str) -> bool:
    stripped = (text or "").strip()
    if not stripped or len(stripped) > 500:
        return False
    lowered = stripped.lower()
    return any(marker in lowered for marker in _COOKIE_WALL_MARKERS)


def _parse_pubmed_efetch_xml(xml_text: str, pmid: str) -> str:
    """Convert NCBI PubMed E-utilities efetch XML into clean Markdown (title + metadata + abstract)."""
    root = ET.fromstring(xml_text)
    article = root.find(".//PubmedArticle")
    if article is None:
        article = root.find(".//PubmedBookArticle")
    if article is None:
        raise ValueError(f"Không tìm thấy dữ liệu PubMed cho PMID {pmid}.")

    def _elem_text(elem: ET.Element | None) -> str:
        if elem is None:
            return ""
        return " ".join("".join(elem.itertext()).split()).strip()

    title = _elem_text(article.find(".//ArticleTitle")) or _elem_text(article.find(".//BookTitle"))
    journal = _elem_text(article.find(".//Journal/Title")) or _elem_text(
        article.find(".//Journal/ISOAbbreviation")
    )
    year = (
        _elem_text(article.find(".//JournalIssue/PubDate/Year"))
        or _elem_text(article.find(".//JournalIssue/PubDate/MedlineDate"))
        or _elem_text(article.find(".//PubDate/Year"))
    )
    doi = ""
    for aid in article.findall(".//ArticleIdList/ArticleId"):
        if (aid.attrib.get("IdType") or "").lower() == "doi":
            doi = _elem_text(aid)
            if doi:
                break

    authors: list[str] = []
    for author in article.findall(".//AuthorList/Author")[:5]:
        last = _elem_text(author.find("LastName"))
        init = _elem_text(author.find("Initials"))
        collective = _elem_text(author.find("CollectiveName"))
        if last:
            authors.append(f"{last} {init}".strip())
        elif collective:
            authors.append(collective)

    abstract_blocks: list[str] = []
    for ab in article.findall(".//Abstract/AbstractText"):
        label = (ab.attrib.get("Label") or "").strip()
        txt = _elem_text(ab)
        if txt:
            abstract_blocks.append(f"**{label}:** {txt}" if label else txt)

    mesh_terms = [
        t
        for m in article.findall(".//MeshHeadingList/MeshHeading/DescriptorName")[:12]
        if (t := _elem_text(m))
    ]

    lines: list[str] = []
    if title:
        lines.append(f"# {title}")
    meta_parts = [p for p in [journal, year, f"PMID: {pmid}", f"DOI: {doi}" if doi else ""] if p]
    if meta_parts:
        lines.append(" | ".join(meta_parts))
    if authors:
        lines.append("Authors: " + ", ".join(authors))
    if abstract_blocks:
        lines.append("## Abstract")
        lines.extend(abstract_blocks)
    if mesh_terms:
        lines.append("Keywords / MeSH: " + ", ".join(mesh_terms))

    markdown = "\n\n".join(lines).strip()
    if len(markdown) < 120:
        raise ValueError(f"Tài liệu PubMed PMID {pmid} không đủ nội dung abstract để xác minh.")
    return markdown


def _parse_europepmc_json(data: dict[str, Any], pmid: str) -> str:
    """Convert EMBL-EBI Europe PMC core search JSON into clean Markdown for a PubMed PMID."""
    results = ((data or {}).get("resultList") or {}).get("result") or []
    item = next((r for r in results if str(r.get("pmid") or "") == str(pmid)), None) or (
        results[0] if results else None
    )
    if not isinstance(item, dict):
        raise ValueError(f"Không tìm thấy dữ liệu Europe PMC cho PMID {pmid}.")

    title = " ".join(str(item.get("title") or "").split()).strip()
    journal_info = item.get("journalInfo") or {}
    journal = " ".join(
        str(((journal_info.get("journal") or {}).get("title")) or item.get("journalTitle") or "").split()
    ).strip()
    year = str(item.get("pubYear") or journal_info.get("yearOfPublication") or "").strip()
    doi = str(item.get("doi") or "").strip()
    authors = " ".join(str(item.get("authorString") or "").split()).strip()
    raw_abstract = str(item.get("abstractText") or "").strip()
    abstract = (
        BeautifulSoup(raw_abstract, "lxml").get_text(" ", strip=True)
        if "<" in raw_abstract
        else raw_abstract
    )

    lines: list[str] = []
    if title:
        lines.append(f"# {title}")
    meta_parts = [p for p in [journal, year, f"PMID: {pmid}", f"DOI: {doi}" if doi else ""] if p]
    if meta_parts:
        lines.append(" | ".join(meta_parts))
    if authors:
        lines.append(f"Authors: {authors}")
    if abstract:
        lines.append("## Abstract")
        lines.append(abstract)

    markdown = "\n\n".join(lines).strip()
    if len(markdown) < 120:
        raise ValueError(f"Tài liệu Europe PMC cho PMID {pmid} không đủ nội dung abstract để xác minh.")
    return markdown


def _extract_crux_percentile(
    loading_exp: dict[str, Any],
    metric_key: str,
    *,
    scale: float = 1.0,
) -> float | None:
    metrics = loading_exp.get("metrics")
    if not isinstance(metrics, dict):
        return None
    item = metrics.get(metric_key)
    if not isinstance(item, dict) or item.get("percentile") is None:
        return None
    try:
        return round(float(item["percentile"]) * scale, 4)
    except (TypeError, ValueError):
        return None


class ScraperAndPSIConnector(BaseConnector):
    """Read-only web scraper, recursive sitemap crawler, and PageSpeed Insights + CrUX client."""

    connector_name: ConnectorName = "scraper_psi"
    cache_scope = "shared"

    @staticmethod
    def _normalize_domain(domain: str) -> str:
        clean = domain.strip().rstrip("/")
        if not (clean.startswith("http://") or clean.startswith("https://")):
            clean = f"https://{clean}"
        return clean

    def _timeout(self) -> float:
        return float(self.config.get("timeout_seconds", 20.0))

    def _crawl_sitemap_recursive(
        self, sitemap_url: str, visited: set[str], max_depth: int = 3
    ) -> list[str]:
        if sitemap_url in visited or max_depth < 0:
            return []
        assert_safe_public_http_url(sitemap_url)
        visited.add(sitemap_url)

        def _req() -> str:
            with httpx.Client(timeout=self._timeout(), follow_redirects=True) as client:
                resp = client.get(sitemap_url)
                assert_safe_public_http_url(str(resp.url))
                resp.raise_for_status()
                return resp.text

        xml_text = self._with_retry(_req)
        soup = BeautifulSoup(xml_text, "xml")

        sitemap_tags = soup.find_all("sitemap")
        if sitemap_tags:
            collected: list[str] = []
            for tag in sitemap_tags:
                loc = tag.find("loc")
                if loc and loc.text.strip():
                    collected.extend(
                        self._crawl_sitemap_recursive(
                            loc.text.strip(), visited, max_depth=max_depth - 1
                        )
                    )
            return list(dict.fromkeys(collected))

        urls: list[str] = []
        for url_tag in soup.find_all("url"):
            loc = url_tag.find("loc")
            if loc and loc.text.strip():
                urls.append(loc.text.strip())
        return list(dict.fromkeys(urls))

    def crawl_sitemap(self, domain: str) -> list[str]:
        base = self._normalize_domain(domain)
        assert_safe_public_http_url(base)
        params = {"domain": base}

        def _produce() -> list[str]:
            if self.mode == "mcp":
                raw = self._call_mcp("crawl_sitemap", {"domain": base})
                return list(raw if isinstance(raw, list) else raw.get("urls", []))
            for candidate in ("sitemap_index.xml", "sitemap.xml"):
                try:
                    urls = self._crawl_sitemap_recursive(f"{base}/{candidate}", set())
                    if urls:
                        return urls
                except Exception:
                    continue
            return []

        return self._cached_call("crawl_sitemap", params, _produce)

    @staticmethod
    def _parse_html_metadata(
        url: str,
        html: str,
        status_code: int,
        final_url: str,
        redirect_chain: list[str],
        initial_status_code: int | None = None,
        x_robots_tag: str | None = None,
    ) -> dict[str, Any]:
        soup = BeautifulSoup(html, "lxml")
        title = soup.title.get_text(strip=True) if soup.title else ""
        h1s = [h.get_text(" ", strip=True) for h in soup.find_all("h1") if h.get_text(strip=True)]
        canonical_tag = soup.find("link", rel=lambda v: v and "canonical" in str(v).lower())
        canonical = str(canonical_tag["href"]).strip() if canonical_tag and canonical_tag.get("href") else None
        robots_tag = soup.find("meta", attrs={"name": lambda v: v and v.lower() == "robots"})
        html_robots = str(robots_tag["content"]).strip() if robots_tag and robots_tag.get("content") else ""
        header_robots = (x_robots_tag or "").strip()
        combined_robots = ", ".join(p for p in (html_robots, header_robots) if p) or None

        host = urlparse(final_url or url).netloc.lower()
        internal_links: list[str] = []
        external_links: list[str] = []
        for a in soup.find_all("a", href=True):
            href = urljoin(final_url or url, str(a["href"]).strip())
            parsed = urlparse(href)
            if parsed.scheme not in ("http", "https"):
                continue
            if parsed.netloc.lower() == host:
                internal_links.append(href)
            else:
                external_links.append(href)

        json_ld: list[dict[str, Any]] = []
        json_ld_errors: list[str] = []
        for idx, script in enumerate(
            soup.find_all("script", attrs={"type": "application/ld+json"}), start=1
        ):
            raw_json = script.get_text(strip=True)
            if not raw_json:
                json_ld_errors.append(f"JSON-LD block #{idx} is empty.")
                continue
            try:
                parsed_json = json.loads(raw_json)
                if isinstance(parsed_json, dict):
                    json_ld.append(parsed_json)
                elif isinstance(parsed_json, list):
                    dict_items = [x for x in parsed_json if isinstance(x, dict)]
                    if len(dict_items) != len(parsed_json):
                        json_ld_errors.append(
                            f"JSON-LD block #{idx} contains non-object entries in array."
                        )
                    json_ld.extend(dict_items)
                else:
                    json_ld_errors.append(
                        f"JSON-LD block #{idx} root must be JSON object or array."
                    )
            except json.JSONDecodeError as exc:
                json_ld_errors.append(f"JSON-LD block #{idx} syntax error: {exc.msg}")

        body_text = soup.get_text(" ", strip=True)
        word_count = len(body_text.split())

        return PageMetadataRecord(
            url=url,
            status_code=status_code,
            initial_status_code=initial_status_code if initial_status_code is not None else status_code,
            final_url=final_url or url,
            redirect_chain=redirect_chain,
            title=title,
            h1=h1s,
            canonical=canonical,
            meta_robots=combined_robots,
            internal_links=list(dict.fromkeys(internal_links)),
            external_links=list(dict.fromkeys(external_links)),
            json_ld=json_ld,
            json_ld_errors=json_ld_errors,
            word_count=word_count,
        ).model_dump(mode="json")

    async def _fetch_all_metadata_async(
        self, urls: list[str], concurrency: int
    ) -> list[dict[str, Any]]:
        sem = asyncio.Semaphore(max(1, concurrency))

        async with httpx.AsyncClient(
            timeout=self._timeout(),
            follow_redirects=True,
            headers={"User-Agent": "SEOAgentPlatformBot/1.0 (+read-only-audit)"},
        ) as client:
            async def _fetch_one(target_url: str) -> dict[str, Any]:
                async with sem:
                    try:
                        assert_safe_public_http_url(target_url)
                        resp = await self._with_retry_async(lambda: client.get(target_url))
                        for hop in resp.history:
                            assert_safe_public_http_url(str(hop.url))
                        assert_safe_public_http_url(str(resp.url))
                        chain = [str(r.url) for r in resp.history]
                        initial_status = (
                            resp.history[0].status_code if resp.history else resp.status_code
                        )
                        return self._parse_html_metadata(
                            url=target_url,
                            html=resp.text,
                            status_code=resp.status_code,
                            initial_status_code=initial_status,
                            final_url=str(resp.url),
                            redirect_chain=chain,
                            x_robots_tag=resp.headers.get("x-robots-tag"),
                        )
                    except Exception as exc:
                        return PageMetadataRecord(
                            url=target_url,
                            status_code=0,
                            initial_status_code=0,
                            final_url=target_url,
                            error=str(exc),
                        ).model_dump(mode="json")

            return list(await asyncio.gather(*[_fetch_one(u) for u in urls]))

    def fetch_page_metadata(
        self, urls: list[str], concurrency: int = 5
    ) -> list[dict[str, Any]]:
        params = {"urls": urls, "concurrency": concurrency}

        def _produce() -> list[dict[str, Any]]:
            if self.mode == "mcp":
                raw = self._call_mcp(
                    "fetch_page_metadata", {"urls": urls, "concurrency": concurrency}
                )
                return [
                    PageMetadataRecord.model_validate(item).model_dump(mode="json")
                    for item in (raw if isinstance(raw, list) else raw.get("items", []))
                ]
            return asyncio.run(self._fetch_all_metadata_async(urls, concurrency))

        return self._cached_call("fetch_page_metadata", params, _produce)

    def resolve_source_url(self, url: str) -> str:
        """Resolve search redirects using HTTP, validating each hop before requesting it."""
        assert_safe_public_http_url(url)
        def _produce() -> str:
            current = url
            with httpx.Client(timeout=self._timeout(), follow_redirects=False) as client:
                for _ in range(6):
                    assert_safe_public_http_url(current)
                    response = self._with_retry(lambda: client.get(current))
                    if response.status_code not in (301, 302, 303, 307, 308):
                        response.raise_for_status()
                        return current
                    location = response.headers.get("location")
                    if not location:
                        raise ValueError("Nguồn chuyển hướng nhưng không có trang đích.")
                    current = urljoin(current, location)
                raise ValueError("Nguồn chuyển hướng quá nhiều lần.")
        return str(self._cached_call("resolve_source_url", {"url": url}, _produce))

    def _fetch_pubmed_markdown(self, pmid: str) -> str:
        api_url = f"{PUBMED_EFETCH_ENDPOINT}?db=pubmed&id={pmid}&retmode=xml"
        assert_safe_public_http_url(api_url)
        browser_ua = (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        )

        def _req_ncbi() -> str:
            headers = {
                "User-Agent": browser_ua,
                "Accept": "application/xml,text/xml;q=0.9,*/*;q=0.8",
            }
            with httpx.Client(timeout=self._timeout(), follow_redirects=True, headers=headers) as client:
                resp = client.get(api_url)
                for hop in resp.history:
                    assert_safe_public_http_url(str(hop.url))
                assert_safe_public_http_url(str(resp.url))
                resp.raise_for_status()
                body = resp.text
                if "rate limit" in body.lower() and "<PubmedArticle" not in body:
                    raise ConnectorRetryableError(
                        f"NCBI E-utilities đang giới hạn tần suất truy vấn cho PMID {pmid}."
                    )
                try:
                    return _parse_pubmed_efetch_xml(body, pmid)
                except ET.ParseError as exc:
                    raise ConnectorRetryableError(
                        f"Phản hồi XML từ NCBI E-utilities chưa hợp lệ cho PMID {pmid}: {exc}"
                    ) from exc

        try:
            return self._with_retry(_req_ncbi)
        except Exception:
            epmc_url = (
                f"{EUROPEPMC_SEARCH_ENDPOINT}?query=EXT_ID:{pmid}%20AND%20SRC:MED"
                "&resultType=core&format=json"
            )
            assert_safe_public_http_url(epmc_url)

            def _req_epmc() -> str:
                headers = {"User-Agent": browser_ua, "Accept": "application/json"}
                with httpx.Client(timeout=self._timeout(), follow_redirects=True, headers=headers) as client:
                    resp = client.get(epmc_url)
                    for hop in resp.history:
                        assert_safe_public_http_url(str(hop.url))
                    assert_safe_public_http_url(str(resp.url))
                    resp.raise_for_status()
                    return _parse_europepmc_json(resp.json(), pmid)

            return self._with_retry(_req_epmc)

    def extract_clean_markdown(self, url: str) -> str:
        assert_safe_public_http_url(url)
        params = {"url": url}

        def _produce() -> str:
            if self.mode == "mcp":
                raw = self._call_mcp("extract_clean_markdown", {"url": url})
                return str(raw.get("markdown") if isinstance(raw, dict) else raw)

            pmid = _extract_pubmed_pmid(url)
            if pmid:
                return self._fetch_pubmed_markdown(pmid)

            def _req() -> httpx.Response:
                headers = {
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/131.0.0.0 Safari/537.36"
                    ),
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
                }
                with httpx.Client(timeout=self._timeout(), follow_redirects=True, headers=headers) as client:
                    resp = client.get(url)
                    for hop in resp.history:
                        assert_safe_public_http_url(str(hop.url))
                    assert_safe_public_http_url(str(resp.url))
                    if resp.status_code == 203:
                        raise ValueError(
                            f"Trang đích trả về HTTP 203 (chặn cookie/trình duyệt), không đọc được nội dung: {url}"
                        )
                    resp.raise_for_status()
                    return resp

            response = self._with_retry(_req)
            if "application/pdf" in response.headers.get("content-type", "").lower() or response.content.startswith(b"%PDF-"):
                from pypdf import PdfReader
                if len(response.content) > 15 * 1024 * 1024:
                    raise ValueError("Tài liệu PDF vượt giới hạn đọc 15 MB.")
                reader = PdfReader(BytesIO(response.content))
                if len(reader.pages) > 200:
                    raise ValueError("Tài liệu PDF vượt giới hạn đọc 200 trang.")
                text = "\n\n".join(page.extract_text() or "" for page in reader.pages)
                if len(text.strip()) < 120:
                    raise ValueError("PDF không có đủ văn bản để đối chiếu; cần bản có thể tìm kiếm hoặc nhận dạng chữ.")
                return text
            soup = BeautifulSoup(response.text, "lxml")
            for noisy in soup(["script", "style", "noscript", "nav", "footer", "aside", "header"]):
                noisy.decompose()

            container = soup.find("article") or soup.find("main") or soup.body or soup
            lines: list[str] = []
            for elem in container.find_all(["h1", "h2", "h3", "p", "li", "table"]):
                if elem.name == "table":
                    for tr in elem.find_all("tr"):
                        cells = [c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])]
                        if any(cells):
                            lines.append("| " + " | ".join(cells) + " |")
                    continue
                text = elem.get_text(" ", strip=True)
                if not text:
                    continue
                if elem.name == "h1":
                    lines.append(f"# {text}")
                elif elem.name == "h2":
                    lines.append(f"## {text}")
                elif elem.name == "h3":
                    lines.append(f"### {text}")
                elif elem.name == "li":
                    lines.append(f"- {text}")
                else:
                    lines.append(text)
            markdown = "\n\n".join(lines)
            if _is_cookie_or_bot_wall(markdown):
                raise ValueError(
                    f"Trang đích yêu cầu bật cookie/JavaScript nên không đọc được nội dung: {url}"
                )
            return markdown

        cached = str(self._cached_call("extract_clean_markdown_v2", params, _produce))
        if _is_cookie_or_bot_wall(cached):
            # Self-heal any poisoned pre-existing disk cache entry without failing silently.
            fresh = _produce()
            if self.cache is not None and self.cache_ttl_hours > 0:
                self.cache.set(
                    connector_name=self.connector_name,
                    method="extract_clean_markdown_v2",
                    params={"mode": self.mode, **params},
                    value=fresh,
                    ttl_seconds=self.cache_ttl_hours * 3600.0,
                    scope_id=self._effective_scope_id(),
                )
            return fresh
        return cached

    def get_pagespeed_cwv(
        self, url: str, strategy: Literal["mobile", "desktop"] = "mobile"
    ) -> CoreWebVitalsRecord:
        """Fetch Lighthouse Lab performance + CrUX Field Web Vitals without faking missing INP as 0 (`F15`)."""
        assert_safe_public_http_url(url)
        params = {"url": url, "strategy": strategy}

        def _produce() -> dict[str, Any]:
            if self.mode == "mcp":
                raw = self._call_mcp(
                    "get_pagespeed_cwv", {"url": url, "strategy": strategy}
                )
                return CoreWebVitalsRecord.model_validate(raw).model_dump(mode="json")

            query_params: dict[str, str] = {"url": url, "strategy": strategy}
            api_key = str(self.credentials.get("psi_api_key", "")).strip()
            if api_key:
                query_params["key"] = api_key

            def _req() -> dict[str, Any]:
                with httpx.Client(timeout=45.0) as client:
                    resp = client.get(PSI_ENDPOINT, params=query_params)
                    resp.raise_for_status()
                    return resp.json()

            data = self._with_retry(_req)
            lh = data.get("lighthouseResult") or {}
            cats = lh.get("categories") or {}
            audits = lh.get("audits") or {}
            perf = float(((cats.get("performance") or {}).get("score") or 0.0) * 100.0)

            # Real-user CrUX field metrics (`loadingExperience` or `originLoadingExperience`)
            crux = data.get("loadingExperience") or {}
            field_scope = "URL"
            if not crux.get("metrics"):
                crux = data.get("originLoadingExperience") or {}
                field_scope = "ORIGIN"

            field_lcp = _extract_crux_percentile(crux, "LARGEST_CONTENTFUL_PAINT_MS")
            field_inp = _extract_crux_percentile(crux, "INTERACTION_TO_NEXT_PAINT_MS")
            # CrUX CLS percentile is scaled by 100 (e.g., 10 -> 0.10)
            field_cls = _extract_crux_percentile(
                crux, "CUMULATIVE_LAYOUT_SHIFT_SCORE", scale=0.01
            )
            field_cat = str(crux.get("overall_category") or "").strip() or None

            lab_lcp = float((audits.get("largest-contentful-paint") or {}).get("numericValue") or 0.0)
            lab_cls = float((audits.get("cumulative-layout-shift") or {}).get("numericValue") or 0.0)
            lab_fcp = float((audits.get("first-contentful-paint") or {}).get("numericValue") or 0.0)
            lab_ttfb = float((audits.get("server-response-time") or {}).get("numericValue") or 0.0)
            raw_tbt = (audits.get("total-blocking-time") or {}).get("numericValue")
            lab_tbt = round(float(raw_tbt), 1) if raw_tbt is not None else None

            raw_lab_inp = (audits.get("interaction-to-next-paint") or {}).get("numericValue")
            # Never assign 0.0 when INP is absent (Lighthouse passive lab runs do not trigger user interactions!)
            effective_inp: float | None = (
                field_inp
                if field_inp is not None
                else (float(raw_lab_inp) if raw_lab_inp is not None and float(raw_lab_inp) > 0 else None)
            )
            has_crux = any(v is not None for v in (field_lcp, field_inp, field_cls))

            return CoreWebVitalsRecord(
                url=url,
                strategy=strategy,
                performance_score=round(perf, 1),
                lcp_ms=field_lcp if field_lcp is not None else lab_lcp,
                inp_ms=effective_inp,
                cls=field_cls if field_cls is not None else lab_cls,
                fcp_ms=lab_fcp,
                ttfb_ms=lab_ttfb,
                tbt_ms=lab_tbt,
                field_lcp_ms=field_lcp,
                field_inp_ms=field_inp,
                field_cls=field_cls,
                field_overall_category=field_cat,
                field_scope=field_scope if has_crux else "NONE",
                field_id=crux.get("id"),
                lab_lcp_ms=lab_lcp,
                lab_cls=lab_cls,
                lab_diagnostics=[{"id": key, "title": value.get("title"), "score": value.get("score"),
                    "display_value": value.get("displayValue")} for key, value in audits.items()
                    if value.get("score") is not None and value["score"] < .9][:20],
                data_source="crux_and_lab" if has_crux else "lab_only",
            ).model_dump(mode="json")

        raw = self._cached_call("get_pagespeed_cwv", params, _produce)
        return CoreWebVitalsRecord.model_validate(raw)

    def health_check(self) -> HealthCheckResult:
        started = time.perf_counter()
        if self.mode == "mcp":
            res = self.mcp_bridge.health_check(self.connector_name) if self.mcp_bridge else HealthCheckResult(
                component=self.connector_name,
                category="connector",
                mode="mcp",
                status="ERROR",
                detail="MCP bridge unavailable",
            )
            res.project_slug = self.project_slug
            return res

        has_psi_key = bool(str(self.credentials.get("psi_api_key", "")).strip())
        return HealthCheckResult(
            component=self.connector_name,
            category="connector",
            mode="direct_api",
            status="OK" if has_psi_key else "WARN",
            detail=(
                "Scraper & PSI API key configured (read-only)"
                if has_psi_key
                else "Scraper ready (read-only); PSI_API_KEY not set (rate-limited public quota)"
            ),
            latency_ms=max(1, int((time.perf_counter() - started) * 1000)),
            project_slug=self.project_slug,
        )
