import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.modules.inspection import tier2_browser


class FakeContext:
    def __init__(self, options):
        self.options = options
        self.route_handler = None
        self.page = FakePage()

    async def route(self, _pattern, handler):
        self.route_handler = handler

    async def new_page(self):
        return self.page

    async def close(self):
        pass


class FakePage:
    url = "https://example.com/"

    async def goto(self, _url, **_kwargs):
        pass

    async def content(self):
        return "<html>rendered</html>"

    async def screenshot(self, **_kwargs):
        return b"screenshot"


class FakeBrowser:
    def __init__(self):
        self.contexts = []
        self.new_context = self._new_context
        self.close = AsyncMock()

    async def _new_context(self, **options):
        context = FakeContext(options)
        self.contexts.append(context)
        return context


class FakePlaywright:
    def __init__(self, browser):
        self.chromium = SimpleNamespace(launch=AsyncMock(return_value=browser))

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        pass


@pytest.mark.asyncio
async def test_tier_two_renders_desktop_mobile_and_blocks_private_requests(monkeypatch):
    browser = FakeBrowser()
    playwright_api = ModuleType("playwright.async_api")
    playwright_api.Error = type("PlaywrightError", (Exception,), {})
    playwright_api.async_playwright = lambda: FakePlaywright(browser)
    monkeypatch.setitem(sys.modules, "playwright", ModuleType("playwright"))
    monkeypatch.setitem(sys.modules, "playwright.async_api", playwright_api)

    def validate_url(url):
        if "127.0.0.1" in url:
            raise ValueError("private address")

    monkeypatch.setattr(tier2_browser, "validate_url", validate_url)
    result = await tier2_browser.render_page("https://example.com")

    assert result.html == result.mobile_html == "<html>rendered</html>"
    assert result.screenshot == result.mobile_screenshot == b"screenshot"
    assert browser.contexts[0].options["viewport"] == {"width": 1280, "height": 900}
    assert browser.contexts[1].options["viewport"] == {"width": 390, "height": 844}
    assert browser.contexts[1].options["user_agent"]

    class FakeRoute:
        request = SimpleNamespace(url="http://127.0.0.1/admin")

        def __init__(self):
            self.aborted = False

        async def abort(self):
            self.aborted = True

        async def continue_(self):
            raise AssertionError("private request should not continue")

    route = FakeRoute()
    await browser.contexts[0].route_handler(route)
    assert route.aborted
    browser.close.assert_awaited_once()
