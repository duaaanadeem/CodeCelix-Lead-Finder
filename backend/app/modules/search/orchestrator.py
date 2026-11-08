
"""Search orchestration helpers: oversampling and stop conditions.

OWNER: Mervat
"""

from dataclasses import dataclass


DEFAULT_OVERSAMPLING_FACTOR = 3


@dataclass(frozen=True)
class OrchestrationDecision:
    should_continue: bool
    target_candidates: int
    remaining_candidates: int
    stop_reason: str | None


def calculate_candidate_target(
    lead_count: int,
    oversampling_factor: int = DEFAULT_OVERSAMPLING_FACTOR,
    max_candidates: int | None = None,
) -> int:
    """Calculate how many candidates should be collected for a search."""

    if lead_count < 1:
        raise ValueError("lead_count must be at least 1")

    if oversampling_factor < 1:
        raise ValueError("oversampling_factor must be at least 1")

    target = lead_count * oversampling_factor

    if max_candidates is not None:
        if max_candidates < 1:
            raise ValueError("max_candidates must be at least 1")
        target = min(target, max_candidates)

    return target


def decide_next_step(
    *,
    lead_count: int,
    accepted_count: int,
    candidates_seen: int,
    max_candidates: int,
    oversampling_factor: int = DEFAULT_OVERSAMPLING_FACTOR,
    cost_cap_reached: bool = False,
    discovery_exhausted: bool = False,
    cancelled: bool = False,
) -> OrchestrationDecision:
    """
    Decide whether the search should continue collecting candidates.

    Stop conditions are checked in priority order:
    cancellation, target reached, cost cap, candidate cap,
    discovery exhaustion.
    """

    target_candidates = calculate_candidate_target(
        lead_count=lead_count,
        oversampling_factor=oversampling_factor,
        max_candidates=max_candidates,
    )

    remaining = max(0, target_candidates - candidates_seen)

    if cancelled:
        return OrchestrationDecision(
            False, target_candidates, remaining, "CANCELLED"
        )

    if accepted_count >= lead_count:
        return OrchestrationDecision(
            False, target_candidates, remaining, "TARGET_REACHED"
        )

    if cost_cap_reached:
        return OrchestrationDecision(
            False, target_candidates, remaining, "COST_CAP"
        )

    if candidates_seen >= max_candidates:
        return OrchestrationDecision(
            False, target_candidates, 0, "CANDIDATE_CAP"
        )

    if discovery_exhausted:
        return OrchestrationDecision(
            False, target_candidates, remaining, "CANDIDATES_EXHAUSTED"
        )

    return OrchestrationDecision(
        True,
        target_candidates,
        remaining,
        None,
    )
