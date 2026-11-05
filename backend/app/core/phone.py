"""Phone number normalization and line-type validation using libphonenumber.

OWNER: Muhammad Ali (Database & Auth)
"""

import phonenumbers
from phonenumbers import PhoneNumberType


def normalize_e164(raw_number: str, country_hint: str = "AE") -> str | None:
    """Parse and format raw telephone string into standard E.164 (+[country][number])."""
    if not raw_number:
        return None
    try:
        parsed = phonenumbers.parse(raw_number, country_hint.upper())
        if phonenumbers.is_valid_number(parsed):
            return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
        return None
    except Exception:
        return None


def is_mobile(raw_number: str, country_hint: str = "AE") -> bool:
    """Check if number line type is mobile or fixed_line_or_mobile."""
    if not raw_number:
        return False
    try:
        parsed = phonenumbers.parse(raw_number, country_hint.upper())
        if not phonenumbers.is_valid_number(parsed):
            return False
        num_type = phonenumbers.number_type(parsed)
        return num_type in (
            PhoneNumberType.MOBILE,
            PhoneNumberType.FIXED_LINE_OR_MOBILE,
        )
    except Exception:
        return False
