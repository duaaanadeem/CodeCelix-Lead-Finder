"""Discovery batch service: provider -> candidate businesses -> business_ids. OWNER: Huzaifa.

Only the contract-independent assessment step is implemented here. It uses the
repository reads plus the pure dedup/suppression matchers and performs no writes,
so the worker/event and business-persistence contracts can be wired later.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from . import repository
from .dedup import (
    DedupResult,
    MatchKind,
    SuppressionResult,
    match_candidate,
    match_suppression,
)
from .schemas import Candidate

if TYPE_CHECKING:
    import asyncpg


@dataclass(frozen=True)
class CandidateAssessment:
    """Read-only outcome for one candidate before any persistence decision."""

    candidate: Candidate
    suppression: SuppressionResult
    dedup: DedupResult | None

    @property
    def is_suppressed(self) -> bool:
        return self.suppression.matched

    @property
    def is_new(self) -> bool:
        return self.dedup is not None and self.dedup.kind is MatchKind.NEW

    @property
    def needs_manual_review(self) -> bool:
        return self.dedup is not None and self.dedup.kind in {
            MatchKind.PHONE_ONLY,
            MatchKind.AMBIGUOUS,
        }


async def assess_candidate(
    conn: asyncpg.Connection,
    candidate: Candidate,
) -> CandidateAssessment:
    """Check suppression first, then match against existing businesses."""

    entries = await repository.load_suppression_entries(conn, candidate)
    suppression = match_suppression(candidate, entries)
    if suppression.matched:
        return CandidateAssessment(candidate, suppression, None)

    existing = await repository.find_matching_businesses(conn, candidate)
    dedup = match_candidate(candidate, existing)
    return CandidateAssessment(candidate, suppression, dedup)


async def assess_candidates(
    conn: asyncpg.Connection,
    candidates: Iterable[Candidate],
) -> list[CandidateAssessment]:
    """Assess candidates in input order without writing to the database."""

    return [await assess_candidate(conn, candidate) for candidate in candidates]
