"""Database queries for immutable inspections and chatbot signatures."""

from typing import Any

from app.core.db import get_db_pool

from .schemas import InspectionResult, VendorMatch


async def insert_inspection(result: InspectionResult) -> str:
    values = result.model_dump()
    async with get_db_pool().acquire() as connection:
        row = await connection.fetchrow(
            """
            INSERT INTO inspections (
                business_id, inspector_version, tier, status, status_detail,
                has_website, final_url, http_status, pages_checked,
                wa_number_e164, wa_status, wa_rule, wa_type,
                wa_type_confidence, wa_source_url, wa_automation_vendor,
                chatbot_value, chatbot_vendor, chatbot_kind, phone_public,
                email_public, confidence, signals, evidence_uri,
                html_snapshot_uri, duration_ms
            )
            VALUES (
                $1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13,
                $14, $15, $16, $17, $18, $19, $20, $21, $22, $23::jsonb,
                $24, $25, $26
            )
            RETURNING id::text
            """,
            values["business_id"], values["inspector_version"], values["tier"],
            values["status"], values["status_detail"], values["has_website"],
            values["final_url"], values["http_status"], values["pages_checked"],
            values["wa_number_e164"], values["wa_status"], values["wa_rule"],
            values["wa_type"], values["wa_type_confidence"], values["wa_source_url"],
            values["wa_automation_vendor"], values["chatbot_value"],
            values["chatbot_vendor"], values["chatbot_kind"], values["phone_public"],
            values["email_public"], values["confidence"],
            result.signals.model_dump_json(), values["evidence_uri"],
            values["html_snapshot_uri"], values["duration_ms"],
        )
    return row["id"]


async def get_fresh_inspection(business_id: str) -> dict[str, Any] | None:
    async with get_db_pool().acquire() as connection:
        return await connection.fetchrow(
            """
            SELECT id::text, business_id, inspector_version, tier, status, status_detail,
                   has_website, final_url, http_status, pages_checked,
                   wa_number_e164, wa_status, wa_rule, wa_type,
                   wa_type_confidence, wa_source_url, wa_automation_vendor,
                   chatbot_value, chatbot_vendor, chatbot_kind, phone_public,
                   email_public, confidence, signals, evidence_uri,
                   html_snapshot_uri, duration_ms
            FROM inspections
            WHERE business_id = $1 AND status = 'OK'
              AND checked_at >= now() - interval '30 days'
            ORDER BY checked_at DESC LIMIT 1
            """,
            business_id,
        )


async def load_chatbot_signatures() -> list[VendorMatch]:
    async with get_db_pool().acquire() as connection:
        rows = await connection.fetch(
            """
            SELECT v.name, v.default_kind, s.match_type, s.pattern
            FROM chatbot_vendors v
            JOIN chatbot_signatures s ON s.vendor_id = v.id
            WHERE v.enabled AND s.enabled
            ORDER BY v.name
            """
        )
    matches: dict[str, VendorMatch] = {}
    for row in rows:
        match = matches.setdefault(
            row["name"],
            VendorMatch(vendor=row["name"], kind=row["default_kind"]),
        )
        match.matched_signatures.append(f"{row['match_type']}:{row['pattern']}")
    return list(matches.values())
