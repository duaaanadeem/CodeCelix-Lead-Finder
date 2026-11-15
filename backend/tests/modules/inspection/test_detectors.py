from app.modules.inspection.detectors.chatbot import detect_chatbot
from app.modules.inspection.detectors.website import inspect_website
from app.modules.inspection.detectors.whatsapp_extract import extract_whatsapp
from app.modules.inspection.detectors.whatsapp_type import classify_whatsapp_type


def test_social_profile_is_not_a_business_website():
    result = inspect_website("https://www.instagram.com/example")

    assert result["has_website"] is False


def test_whatsapp_link_with_number_is_confirmed():
    result = extract_whatsapp(
        '<a href="https://wa.me/+1234567890">Chat on WhatsApp</a>'
    )

    assert result["wa_number_e164"] == "+1234567890"
    assert result["wa_status"] == "CONFIRMED"


def test_whatsapp_vendor_is_automated():
    result = classify_whatsapp_type("Powered by WATI")

    assert result["wa_type"] == "AUTOMATED"


def test_chatbot_marker_is_detected():
    result = detect_chatbot("Intercom chat-widget loaded")

    assert result["chatbot_value"] == "YES"
