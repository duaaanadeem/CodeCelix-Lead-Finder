"""Optional Tier 2 Playwright rendering for JavaScript-heavy websites."""

from dataclasses import dataclass

from .safety import validate_url


@dataclass
class BrowserInspectionPage:
    url: str
    html: str
    screenshot: bytes


async def render_page(url: str) -> BrowserInspectionPage:
    """Render one page in an isolated context with a hard 45 second limit."""
    validate_url(url)
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise RuntimeError("Playwright is required for tier 2 inspection") from exc

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        try:
            context = await browser.new_context(
                viewport={"width": 1280, "height": 900},
                user_agent="CodeCelixLeadFinderInspector/1.0",
            )
            try:
                page = await context.new_page()
                await page.goto(url, wait_until="domcontentloaded", timeout=45_000)
                return BrowserInspectionPage(
                    url=page.url,
                    html=await page.content(),
                    screenshot=await page.screenshot(full_page=True),
                )
            finally:
                await context.close()
        finally:
            await browser.close()
