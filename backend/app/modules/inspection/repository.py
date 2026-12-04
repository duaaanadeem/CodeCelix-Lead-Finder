"""Database queries for immutable inspections and chatbot signatures."""

from typing import Any

from app.core.db import get_db_pool

from .schemas import InspectionResult, VendorMatch


async def insert_inspection(result: InspectionResult, job_id: str) -> str:
    values = result.model_dump()

    async with get_db_pool().acquire() as connection:
        async with connection.transaction():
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
            await link_inspection(
                connection,
                job_id,
                values["business_id"],
                row["id"],
                values["status"],
            )
    return row["id"]


async def link_inspection(
    connection,
    job_id: str,
    business_id: str,
    inspection_id: str,
    inspection_status: str,
) -> None:
    candidate_status = (
        "FAILED" if inspection_status in {"ERROR", "TIMEOUT"} else "INSPECTED"
    )
    last_error = (
        inspection_status if candidate_status == "FAILED" else None
    )
    reject_reason = (
        "INSPECTION_FAILED" if candidate_status == "FAILED" else None
    )
    row = await connection.fetchval(
        """
        UPDATE job_candidates
        SET inspection_id = $3, status = $4, last_error = $5, reject_reason = $6
        WHERE job_id = $1
          AND business_id = $2
          AND (inspection_id IS NULL OR inspection_id = $3::uuid)
        RETURNING id
        """,
        job_id,
        business_id,
        inspection_id,
        candidate_status,
        last_error,
        reject_reason,
    )
    if row is None:
        raise ValueError(
            f"Could not link inspection {inspection_id} "
            f"to candidate {business_id} in job {job_id}"
        )


async def link_existing_inspection(
    job_id: str, business_id: str, inspection_id: str, inspection_status: str
) -> None:
    async with get_db_pool().acquire() as connection:
        async with connection.transaction():
            await link_inspection(
                connection,
                job_id,
                business_id,
                inspection_id,
                inspection_status,
            )


async def get_fresh_inspection(business_id: str) -> dict[str, Any] | None:
    async with get_db_pool().acquire() as connection:
        return await connection.fetchrow(
            """
            SELECT id::text, business_id::text, inspector_version, tier, status, status_detail,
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
            SELECT v.name, v.default_kind, v.is_website_chatbot,
                   v.is_whatsapp_automation, s.match_type, s.pattern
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
            VendorMatch(
                vendor=row["name"],
                kind=row["default_kind"],
                is_website_chatbot=row["is_website_chatbot"],
                is_whatsapp_automation=row["is_whatsapp_automation"],
            ),
        )
        match.matched_signatures.append(f"{row['match_type']}:{row['pattern']}")
    return list(matches.values())


async def is_job_running(job_id: str) -> bool:
    """Return True if job is RUNNING, needs leads, and owner is within daily quota."""
    async with get_db_pool().acquire() as connection:
        should_continue = await connection.fetchval(
            """
            SELECT j.status = 'RUNNING'
               AND j.accepted_count < j.lead_count
               AND (
                   u.role = 'admin'
                   OR COALESCE(
                       (
                           SELECT SUM(sj.accepted_count)
                           FROM search_jobs sj
                           WHERE sj.user_id = u.id
                             AND sj.status <> 'FAILED'
                             AND (sj.created_at AT TIME ZONE 'UTC')::date = (NOW() AT TIME ZONE 'UTC')::date
                       ),
                       0
                   ) < COALESCE(
                       u.daily_lead_cap,
                       (SELECT (value #>> '{}')::int FROM app_limits WHERE key = 'daily_lead_cap_per_user'),
                       500
                   )
               )
            FROM search_jobs j
            JOIN users u ON u.id = j.user_id
            WHERE j.id = $1
            """,
            job_id,
        )
    return bool(should_continue)


async def mark_candidate_inspecting(job_id: str, business_id: str) -> None:
    """Mark a queued candidate as actively INSPECTING."""
    async with get_db_pool().acquire() as connection:
        await connection.execute(
            """
            UPDATE job_candidates
            SET status = 'INSPECTING',
                attempts = attempts + 1,
                updated_at = NOW()
            WHERE job_id = $1
              AND business_id = $2
              AND status IN ('DISCOVERED', 'QUEUED')
            """,
            job_id,
            business_id,
        )
