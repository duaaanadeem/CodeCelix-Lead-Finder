"""Tier 1 cheap HTTP fetch and lightweight HTML signal extraction."""

import re
from dataclasses import dataclass
from urllib.parse import urljoin

import httpx

from .safety import USER_AGENT, validate_url


@dataclass
class HttpInspectionPage:
    url: str
    status_code: int
    html: str
    script_sources: list[str]
    links: list[str]


async def fetch_page(url: str) -> HttpInspectionPage:
    validate_url(url)
    current_url = url
    async with httpx.AsyncClient(
        follow_redirects=False,
        timeout=httpx.Timeout(15.0),
        headers={"User-Agent": USER_AGENT},
    ) as client:
        for _ in range(5):
            response = await client.get(current_url)
            if not response.is_redirect:
                break
            location = response.headers.get("location")
            if not location:
                raise ValueError("website returned an invalid redirect")
            current_url = urljoin(current_url, location)
            validate_url(current_url)
        else:
            raise ValueError("website exceeded the redirect limit")

    if response.is_redirect:
        raise ValueError("website returned an invalid redirect")
    html = response.text[:2_000_000]
    return HttpInspectionPage(
        url=str(response.url),
        status_code=response.status_code,
        html=html,
        script_sources=re.findall(r'<script[^>]+src=["\']([^"\']+)', html, re.I),
        links=re.findall(r'<a[^>]+href=["\']([^"\']+)', html, re.I),
    )
