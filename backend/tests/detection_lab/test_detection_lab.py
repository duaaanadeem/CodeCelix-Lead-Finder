import pytest

from app.modules.inspection.detectors.chatbot import detect_chatbot
from app.modules.inspection.detectors.whatsapp_type import classify_whatsapp_type
from app.modules.inspection.schemas import VendorMatch
from app.modules.inspection.safety import robots_allowed, validate_url
from app.modules.inspection.tier1_http import HttpInspectionPage, fetch_site


CHATBOT_SCRIPT_FIXTURES = (
    ("Intercom", "widget.intercom.io"),
    ("Drift", "js.driftt.com"),
    ("Crisp", "client.crisp.chat"),
    ("Tawk.to", "embed.tawk.to"),
    ("Tidio", "code.tidio.co"),
    ("LiveChat", "cdn.livechatinc.com"),
    ("Zendesk", "static.zdassets.com"),
    ("Freshchat", "wchat.freshchat.com"),
    ("HubSpot Conversations", "js.usemessages.com"),
    ("Olark", "static.olark.com"),
    ("Zoho SalesIQ", "salesiq.zoho.com"),
    ("JivoChat", "code.jivosite.com"),
    ("Smartsupp", "smartsuppchat.com"),
    ("Podium", "connect.podium.com"),
    ("Botpress", "cdn.botpress.cloud"),
    ("Landbot", "cdn.landbot.io"),
    ("Voiceflow", "cdn.voiceflow.com"),
    ("Kommunicate", "widget.kommunicate.io"),
    ("Ada", "static.ada.support"),
    ("Dialogflow Messenger", "gstatic.com/dialogflow-console/fast/messenger"),
)

WHATSAPP_AUTOMATION_FIXTURES = (
    "WhatsApp chatbot",
    "WhatsApp bot",
    "WATI",
    "wati.io",
    "respond.io",
    "Interakt",
    "Twilio",
    "360dialog",
    "Powered by AiSensy",
    "SleekFlow WhatsApp automation",
)

NO_CHATBOT_FIXTURES = (
    "<html><body>Welcome to our company</body></html>",
    "<html><body>Contact us by telephone</body></html>",
    "<html><body>Our opening hours are listed here</body></html>",
    "<html><body>Read our latest news</body></html>",
    "<html><body>Find our office location</body></html>",
    "<html><body>Meet our staff</body></html>",
    "<html><body>Book an appointment</body></html>",
    "<html><body>View our menu</body></html>",
    "<html><body>Browse our services</body></html>",
    "<html><body>Terms and privacy information</body></html>",
)


@pytest.mark.parametrize(("vendor_name", "script_host"), CHATBOT_SCRIPT_FIXTURES)
def test_seeded_chatbot_script_signatures(vendor_name, script_host):
    vendor = VendorMatch(
        vendor=vendor_name,
        kind="LIVE_CHAT",
        is_website_chatbot=True,
        matched_signatures=[f"SCRIPT_SRC:{script_host}"],
    )

    result = detect_chatbot(
        '<script src="https://' + script_host + '/loader.js"></script>',
        [f"https://{script_host}/loader.js"],
        [vendor],
    )

    assert result["chatbot_value"] == "YES"
    assert result["chatbot_vendor"] == vendor_name


@pytest.mark.parametrize("page_text", WHATSAPP_AUTOMATION_FIXTURES)
def test_whatsapp_automation_detection_lab(page_text):
    assert classify_whatsapp_type(page_text)["wa_type"] == "AUTOMATED"


@pytest.mark.parametrize("page_html", NO_CHATBOT_FIXTURES)
def test_negative_chatbot_detection_lab(page_html):
    assert detect_chatbot(page_html)["chatbot_value"] == "NO"


def test_vendor_signature_does_not_match_an_unrelated_page():
    vendor = VendorMatch(
        vendor="Intercom",
        is_website_chatbot=True,
        matched_signatures=["SCRIPT_SRC:widget.intercom.io"],
    )

    result = detect_chatbot("<html><body>Company page</body></html>", [], [vendor])

    assert result["chatbot_value"] == "NO"


@pytest.mark.parametrize(
    "link",
    [
        "https://wa.me/",
        "https://chat.whatsapp.com/invite-code",
        "https://api.whatsapp.com/send",
    ],
)
def test_whatsapp_link_without_a_number_is_not_a_confirmed_number(link):
    from app.modules.inspection.detectors.whatsapp_extract import extract_whatsapp

    result = extract_whatsapp(f'<a href="{link}">WhatsApp</a>')

    assert result.get("wa_number_e164") is None
    assert result["wa_status"] is None
    assert result["links"]


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        ('<a href="https://wa.me/15551234567">WhatsApp</a>', "+15551234567"),
        (
            '<a href="https://api.whatsapp.com/send?phone=15551234567">Chat</a>',
            "+15551234567",
        ),
    ],
)
def test_confirmed_whatsapp_link_numbers_are_normalized(html, expected):
    from app.modules.inspection.detectors.whatsapp_extract import extract_whatsapp

    result = extract_whatsapp(html)

    assert result["wa_number_e164"] == expected
    assert result["wa_status"] == "CONFIRMED"


def test_url_safety_rejects_localhost_without_dns_lookup():
    with pytest.raises(ValueError, match="private or reserved"):
        validate_url("http://localhost/admin")


@pytest.mark.asyncio
async def test_cached_robots_rules_are_applied(monkeypatch):
    import app.modules.inspection.safety as safety

    parser = safety.RobotFileParser()
    parser.parse(["User-agent: *", "Disallow: /private"])
    monkeypatch.setattr(
        safety,
        "_robots_cache",
        {"https://example.com": (safety.time.monotonic(), parser)},
    )
    monkeypatch.setattr(safety, "validate_url", lambda _url: None)

    assert await robots_allowed("https://example.com/public") is True
    assert await robots_allowed("https://example.com/private/data") is False


@pytest.mark.asyncio
async def test_multi_page_crawl_prioritizes_same_origin_and_honors_cap(monkeypatch):
    import app.modules.inspection.tier1_http as tier1_http

    async def get_limit(_key, default):
        return default

    pages = {
        "https://example.com/": HttpInspectionPage(
            url="https://example.com/",
            status_code=200,
            html="home",
            script_sources=[],
            links=["/about", "/contact", "/services", "https://other.example/x"],
        ),
        "https://example.com/contact": HttpInspectionPage(
            url="https://example.com/contact",
            status_code=200,
            html="contact",
            script_sources=[],
            links=[],
        ),
        "https://example.com/about": HttpInspectionPage(
            url="https://example.com/about",
            status_code=200,
            html="about",
            script_sources=[],
            links=[],
        ),
    }

    async def fake_fetch_page(url):
        return pages[url]

    monkeypatch.setattr(tier1_http, "get_limit", get_limit)
    monkeypatch.setattr(tier1_http, "fetch_page", fake_fetch_page)

    site = await fetch_site("https://example.com/", max_pages=3)

    assert [page.url for page in site.pages] == [
        "https://example.com/",
        "https://example.com/contact",
        "https://example.com/about",
    ]
