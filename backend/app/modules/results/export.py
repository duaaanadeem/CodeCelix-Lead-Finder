
"""CSV and XLSX export utilities.

OWNER: Mervat Gomaa.
"""

import csv
from io import BytesIO, StringIO
from datetime import datetime
from decimal import Decimal

from openpyxl import Workbook


EXPORT_COLUMNS = [
    ("Business Name", "name"),
    ("Website", "website_url"),
    ("Address", "address"),
    ("City", "city"),
    ("Country", "country"),
    ("Niche", "niche"),
    ("WhatsApp Number", "wa_number_e164"),
    ("WhatsApp Status", "wa_status"),
    ("WhatsApp Type", "wa_type"),
    ("Chatbot", "chatbot_value"),
    ("Has Website", "has_website"),
    ("Confidence", "confidence"),
    ("Hot Lead", "hot_lead"),
    ("Created At", "created_at"),
]


def _format_value(value):
    if isinstance(value, datetime):
        return value.isoformat()

    if isinstance(value, Decimal):
        return float(value)

    return value

def _escape_spreadsheet_formula(value):
    """Prevent CSV and Excel formula injection."""
    if not isinstance(value, str):
        return value

    stripped = value.lstrip(" \t\r\n")

    if (
        value.startswith(("\t", "\r"))
        or stripped.startswith(("=", "+", "-", "@"))
    ):
        return "'" + value

    return value

def create_csv(rows: list[dict]) -> bytes:
    """Create CSV content from lead rows."""

    output = StringIO(newline="")
    writer = csv.writer(output)

    writer.writerow([label for label, _ in EXPORT_COLUMNS])

    for row in rows:
        writer.writerow([
            _escape_spreadsheet_formula(_format_value(row.get(key)))
            for _, key in EXPORT_COLUMNS
        ])

    return output.getvalue().encode("utf-8-sig")


def create_xlsx(rows: list[dict]) -> bytes:
    """Create Excel XLSX content from lead rows."""

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Leads"

    worksheet.append([label for label, _ in EXPORT_COLUMNS])

    for row in rows:
        worksheet.append([
            _escape_spreadsheet_formula(_format_value(row.get(key)))
            for _, key in EXPORT_COLUMNS
        ])

    worksheet.freeze_panes = "A2"
    worksheet.auto_filter.ref = worksheet.dimensions

    output = BytesIO()
    workbook.save(output)

    return output.getvalue()
