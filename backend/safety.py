"""Operational gates. None establish that a support fix is actually correct."""

from dataclasses import dataclass
from decimal import Decimal
from math import fsum, isfinite
from typing import Literal


def _finite(x):
    try:
        return type(x) in (int, float) and isfinite(x)
    except OverflowError:
        return False


def _unit(x):
    return _finite(x) and 0 <= x <= 1


def expected_loss_gate(
    p_correct,
    wrong_cost,
    review_cost,
    *,
    eligible,
    reviewer_error=0,
    reviewer_wrong_cost=0,
) -> bool:
    """Compare (1-p)*W against H + reviewer_error*reviewer_wrong_cost.

    Costs are incremental and in the same units; correct reuse costs zero.
    Eligibility must be independently established; scores are not probabilities.
    A caller-supplied p is not validated for real-world calibration here.
    """
    if (
        not all(
            _finite(c) and c >= 0
            for c in (wrong_cost, review_cost, reviewer_wrong_cost)
        )
        or wrong_cost == 0
        or not _unit(reviewer_error)
        or (p_correct is not None and not _unit(p_correct))
    ):
        raise ValueError("Invalid probability or cost")
    if eligible is not True or p_correct is None:
        return False
    p, w, h, e, rw = map(
        lambda x: Decimal(str(x)),
        (p_correct, wrong_cost, review_cost, reviewer_error, reviewer_wrong_cost),
    )
    return (1 - p) * w <= h + e * rw


@dataclass(frozen=True)
class Observation:
    score: float
    loss: float  # Bounded [0,1] potential loss if answered; abstaining incurs zero safety loss.


@dataclass(frozen=True)
class TimedObservation(Observation):
    timestamp: float  # Same time unit as now and half_life.


@dataclass(frozen=True)
class Calibration:
    threshold: float | None  # None means reject all.
    risk: float  # Selection criterion (not a conditional error estimate or a confidence bound).
    effective_n: float

    def accepts(self, score: float) -> bool:
        return self.threshold is not None and _finite(score) and score >= self.threshold


def _calibrate(rows, thresholds, alpha, weights, effective_n, penalty):
    if not _unit(alpha) or not all(_finite(t) for t in thresholds):
        raise ValueError("Invalid threshold grid or target risk")
    if any(not _finite(r.score) or not _unit(r.loss) for r in rows):
        raise ValueError("Scores must be finite and losses in [0, 1]")
    total = fsum(weights)
    if total > 0 and effective_n >= 2:
        for threshold in sorted(set(thresholds)):
            loss = fsum(
                w * r.loss
                for r, w in zip(rows, weights, strict=True)
                if r.score >= threshold
            )
            risk = (loss + penalty) / (total + penalty)
            if risk <= alpha:
                return Calibration(threshold, risk, effective_n)
    return Calibration(None, 0.0, effective_n)


def conformal_risk(rows, thresholds, alpha) -> Calibration:
    """Finite-sample conformal risk control with a unit worst-case correction.

    With exchangeable calibration and next examples, a scoring model and
    threshold grid fixed independently of calibration, and losses L(t) =
    loss_if_answered * 1[score >= t] in [0,1], select the least restrictive
    grid threshold with (sum L + 1)/(n+1) <= alpha, else reject all. The
    target is marginal expected loss per example, not conditional risk among
    accepted cases, subgroup risk, or a high-probability statement. Reusing a
    tuned grid or labels, nonexchangeability, and label errors can break it.
    Uses an extra conservative reject-all floor for fewer than two examples.
    """
    rows = tuple(rows)
    return _calibrate(rows, tuple(thresholds), alpha, [1] * len(rows), len(rows), 1)


def drift_calibration(
    rows, thresholds, alpha, *, now, half_life, min_effective_n=2
) -> Calibration:
    """Exponential recency heuristic with a worst-case pseudo-observation.

    Rejects low Kish effective sample sizes; no distribution-free guarantee
    under time dependence or drift. Recency is not a density ratio, and the
    effective sample size does not correct for dependence or label delays.
    """
    rows = tuple(rows)
    if (
        not _finite(now)
        or not _finite(half_life)
        or half_life <= 0
        or not _finite(min_effective_n)
        or min_effective_n < 2
        or any(not _finite(r.timestamp) or r.timestamp > now for r in rows)
    ):
        raise ValueError("Invalid time or effective sample size")
    # Scale to newest weight=1; Kish ESS and the relative penalty are scale-invariant.
    newest = max((r.timestamp for r in rows), default=now)
    # Subtract in decimal so opposite extremes do not overflow before scaling.
    weights = [
        2.0
        ** float(
            (Decimal(str(r.timestamp)) - Decimal(str(newest))) / Decimal(str(half_life))
        )
        for r in rows
    ]
    ess = fsum(weights) ** 2 / fsum(w * w for w in weights) if weights else 0.0
    thresholds = tuple(thresholds)
    return _calibrate(
        rows, thresholds if ess >= min_effective_n else (), alpha, weights, ess, 1
    )


@dataclass(frozen=True)
class Audit:
    classification: Literal["affected", "verify", "excluded", "quarantine"]
    reason: str


def audit_exposure(
    *,
    target_tenant,
    target_revision,
    target_version,
    target_environment,
    tenant,
    revision,
    version,
    environment,
    usage,
    has_trace,
) -> Audit:
    """Exclude explicit contradictions; otherwise verify missing evidence.

    Assumes known fields are accurate. Cannot recover unobserved replies or
    detect forged traces. Unknown tenant identity must never be looked up.
    """
    if not tenant:
        return Audit("quarantine", "unknown_tenant")
    if tenant != target_tenant:
        return Audit("excluded", "different_tenant")
    for value, expected, field in (
        (revision, target_revision, "revision"),
        (version, target_version, "version"),
        (environment, target_environment, "environment"),
    ):
        if value is not None and value != expected:
            return Audit("excluded", f"different_{field}")
    if usage in ("viewed", "selected", "not_used"):
        return Audit("excluded", "not_used")
    if None in (revision, version, environment) or usage != "used" or not has_trace:
        return Audit("verify", "incomplete_usage_evidence")
    return Audit("affected", "confirmed_use_in_corrected_scope")


@dataclass(frozen=True)
class CheckedSource:
    revision_id: str
    text: str


@dataclass(frozen=True)
class AnswerDecision:
    accepted: bool
    reason: str


def reject_answer(
    candidate, *, sources, p_correct, wrong_cost, review_cost
) -> AnswerDecision:
    """Reject untrusted black-box output unless it exactly quotes an eligible fix.

    Sources must come from the trusted, tenant-scoped current registry, not the
    model. This is not semantic verification, jailbreak detection or a claim
    that approved text is safe. Do not obtain p_correct from this model output.
    """
    if (
        type(candidate) is not dict
        or candidate.keys() != {"revision_id", "answer"}
        or any(
            type(candidate[key]) is not str or not candidate[key].strip()
            for key in candidate
        )
    ):
        return AnswerDecision(False, "malformed_candidate")
    sources = tuple(sources)
    if len({s.text for s in sources}) > 1:
        return AnswerDecision(False, "conflicting_sources")
    if not any(
        s.revision_id == candidate["revision_id"] and s.text == candidate["answer"]
        for s in sources
    ):
        return AnswerDecision(False, "unsupported_or_stale_answer")
    if not expected_loss_gate(p_correct, wrong_cost, review_cost, eligible=True):
        return AnswerDecision(False, "expected_loss_or_missing_calibration")
    return AnswerDecision(True, "approved_exact_answer")
