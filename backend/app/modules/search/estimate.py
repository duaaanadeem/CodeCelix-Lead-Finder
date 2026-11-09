
"""Estimate search job duration using historical niche yield data.

OWNER: Mervat
"""

import asyncpg


DEFAULT_YIELD_RATIO = 0.15
DEFAULT_MINUTES_P50 = 25.0
DEFAULT_MINUTES_P90 = 45.0


async def estimate_job_runtime(
    conn: asyncpg.Connection,
    country: str,
    niche: str,
    lead_count: int,
) -> dict:
    """
    Estimate candidate requirements and runtime for a search job.

    Historical yield data takes priority over configured yield priors.
    """

    if lead_count < 1:
        raise ValueError("lead_count must be at least 1")

    historical = await conn.fetchrow(
        """
        SELECT
            yield_ratio,
            minutes_per_lead_p50,
            minutes_per_lead_p90
        FROM v_niche_yield
        WHERE country = $1
          AND LOWER(niche) = LOWER($2)
        """,
        country,
        niche,
    )

    if (
        historical is not None
        and historical["yield_ratio"] is not None
        and historical["yield_ratio"] > 0
    ):
        yield_ratio = float(historical["yield_ratio"])

        minutes_p50_per_lead = (
            float(historical["minutes_per_lead_p50"])
            if historical["minutes_per_lead_p50"] is not None
            else DEFAULT_MINUTES_P50
        )

        minutes_p90_per_lead = (
            float(historical["minutes_per_lead_p90"])
            if historical["minutes_per_lead_p90"] is not None
            else minutes_p50_per_lead
        )

        source = "historical"

    else:
        prior = await conn.fetchrow(
            """
            SELECT yield_ratio, minutes_p50, minutes_p90
            FROM yield_priors
            WHERE country = $1
              AND LOWER(niche) = LOWER($2)
            """,
            country,
            niche,
        )

        if prior is not None:
            yield_ratio = float(
                prior["yield_ratio"] or DEFAULT_YIELD_RATIO
            )
            minutes_p50_per_lead = float(
                prior["minutes_p50"] or DEFAULT_MINUTES_P50
            )
            minutes_p90_per_lead = float(
                prior["minutes_p90"] or DEFAULT_MINUTES_P90
            )
            source = "prior"
        else:
            yield_ratio = DEFAULT_YIELD_RATIO
            minutes_p50_per_lead = DEFAULT_MINUTES_P50
            minutes_p90_per_lead = DEFAULT_MINUTES_P90
            source = "default"

    estimated_candidates = round(lead_count / yield_ratio)

    return {
        "yield_ratio": yield_ratio,
        "estimated_candidates": estimated_candidates,
        "minutes_p50": round(
            minutes_p50_per_lead * lead_count,
            2,
        ),
        "minutes_p90": round(
            minutes_p90_per_lead * lead_count,
            2,
        ),
        "source": source,
    }
