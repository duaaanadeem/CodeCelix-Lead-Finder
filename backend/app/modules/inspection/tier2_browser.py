"""Tier 2 Playwright rendering for JavaScript-heavy websites."""

from dataclasses import dataclass

from app.core.config import settings

from .safety import validate_url


@dataclass
class BrowserInspectionPage:
    url: str
    html: str
    screenshot: bytes
    mobile_html: str
    mobile_screenshot: bytes


async def render_page(url: str) -> BrowserInspectionPage:
    """Render desktop and mobile pages in isolated contexts."""
    validate_url(url)
    try:
        from playwright.async_api import Error as PlaywrightError
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise RuntimeError("Playwright is required for tier 2 inspection") from exc

    try:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(
                headless=settings.PLAYWRIGHT_HEADLESS
            )
            try:
                desktop = await _render_context(
                    browser,
                    url,
                    viewport={"width": 1280, "height": 900},
                )
                mobile = await _render_context(
                    browser,
                    url,
                    viewport={"width": 390, "height": 844},
                    user_agent=(
                        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                        "AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1"
                    ),
                )
                return BrowserInspectionPage(
                    url=desktop[0],
                    html=desktop[1],
                    screenshot=desktop[2],
                    mobile_html=mobile[1],
                    mobile_screenshot=mobile[2],
                )
            finally:
                await browser.close()
    except PlaywrightError as exc:
        raise RuntimeError("tier 2 browser inspection failed") from exc


async def _render_context(
    browser,
    url: str,
    viewport: dict[str, int],
    user_agent: str | None = None,
) -> tuple[str, str, bytes]:
    context_options = {"viewport": viewport}
    if user_agent:
        context_options["user_agent"] = user_agent
    context = await browser.new_context(**context_options)
    try:
        page = await context.new_page()
        await page.goto(
            url,
            wait_until="domcontentloaded",
            timeout=settings.INSPECTOR_TIMEOUT_SECONDS * 1000,
        )
        return (
            page.url,
            await page.content(),
            await page.screenshot(full_page=True),
        )
    finally:
        await context.close()
