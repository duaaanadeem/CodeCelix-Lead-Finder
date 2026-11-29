"""Tier 1 cheap HTTP fetch and lightweight HTML signal extraction."""

import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

from app.core.limits import get_limit

from .safety import (
    InspectionBlockedError,
    USER_AGENT,
    acquire_domain_slot,
    robots_allowed,
    validate_url,
)

MAX_PAGES_PER_SITE = 5
MAX_HTML_BYTES = 2_000_000
PAGE_PRIORITY = ("contact", "about", "service", "location", "team")


@dataclass
class HttpInspectionPage:
    url: str
    status_code: int
    html: str
    script_sources: list[str]
    links: list[str]


@dataclass
class HttpInspectionSite:
    homepage: HttpInspectionPage
    pages: list[HttpInspectionPage]

    @property
    def html(self) -> str:
        return "\n".join(page.html for page in self.pages)

    @property
    def script_sources(self) -> list[str]:
        return [script for page in self.pages for script in page.script_sources]

    @property
    def links(self) -> list[str]:
        return [link for page in self.pages for link in page.links]


async def fetch_page(url: str) -> HttpInspectionPage:
    validate_url(url)
    if not await robots_allowed(url):
        raise InspectionBlockedError("robots.txt disallows inspection")

    current_url = url
    response: httpx.Response
    for redirect_number in range(6):
        validate_url(current_url)
        if not await robots_allowed(current_url):
            raise InspectionBlockedError("robots.txt disallows inspection")
        semaphore = await acquire_domain_slot(current_url)
        try:
            async with httpx.AsyncClient(
                follow_redirects=False,
                timeout=httpx.Timeout(15.0),
                headers={"User-Agent": USER_AGENT},
            ) as client:
                async with client.stream("GET", current_url) as streamed:
                    body = bytearray()
                    if not streamed.is_redirect:
                        async for chunk in streamed.aiter_bytes():
                            remaining = MAX_HTML_BYTES - len(body)
                            if remaining <= 0:
                                break
                            body.extend(chunk[:remaining])
                            if len(chunk) > remaining:
                                break
                    response_headers = httpx.Headers(
                        [
                            (key, value)
                            for key, value in streamed.headers.multi_items()
                            if key.lower()
                            not in {"content-encoding", "content-length", "transfer-encoding"}
                        ]
                    )
                    response = httpx.Response(
                        status_code=streamed.status_code,
                        headers=response_headers,
                        content=bytes(body),
                        request=streamed.request,
                        extensions=streamed.extensions,
                    )
        finally:
            semaphore.release()
        if not response.is_redirect:
            break
        if redirect_number == 5:
            raise ValueError("website exceeded the redirect limit")
        location = response.headers.get("location")
        if not location:
            raise ValueError("website returned an invalid redirect")
        current_url = urljoin(current_url, location)

    if response.is_redirect:
        raise ValueError("website returned an invalid redirect")
    html = response.content.decode(
        response.encoding or "utf-8", errors="replace"
    )
    return HttpInspectionPage(
        url=str(response.url),
        status_code=response.status_code,
        html=html,
        script_sources=re.findall(r'<script[^>]+src=["\']([^"\']+)', html, re.I),
        links=re.findall(r'<a[^>]+href=["\']([^"\']+)', html, re.I),
    )


async def fetch_site(
    url: str,
    discovered_links: list[str] | None = None,
    max_pages: int = MAX_PAGES_PER_SITE,
) -> HttpInspectionSite:
    """Fetch the homepage and up to four relevant same-host pages."""
    configured_limit = int(await get_limit("max_pages_per_site", max_pages))
    page_limit = min(max(min(max_pages, configured_limit), 1), MAX_PAGES_PER_SITE)
    homepage = await fetch_page(url)
    pages = [homepage]
    origin_netloc = urlsplit(homepage.url).netloc.lower()
    visited = {homepage.url}
    candidates = [
        *[urljoin(homepage.url, link) for link in (discovered_links or [])],
        *[urljoin(homepage.url, link) for link in homepage.links],
    ]

    while candidates and len(pages) < page_limit:
        candidates = sorted(
            set(candidates) - visited,
            key=lambda candidate: (
                next(
                    (
                        index
                        for index, marker in enumerate(PAGE_PRIORITY)
                        if marker in urlsplit(candidate).path.lower()
                    ),
                    len(PAGE_PRIORITY),
                ),
                candidate,
            ),
        )
        if not candidates:
            break
        candidate = candidates.pop(0)
        visited.add(candidate)
        parsed = urlsplit(candidate)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.netloc.lower() != origin_netloc
        ):
            continue
        try:
            fetched = await fetch_page(candidate)
            pages.append(fetched)
            candidates.extend(
                urljoin(fetched.url, link) for link in fetched.links
            )
        except InspectionBlockedError:
            continue
        except (httpx.HTTPError, OSError, ValueError):
            continue
    return HttpInspectionSite(homepage=homepage, pages=pages)
