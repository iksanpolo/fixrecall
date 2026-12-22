import pytest


def test_cost_gate_and_hard_veto():
    from backend.safety import expected_loss_gate

    assert expected_loss_gate(0.8, 5, 1, eligible=True)
    assert not expected_loss_gate(0.79, 5, 1, eligible=True)
    assert not expected_loss_gate(None, 5, 1, eligible=True)
    assert not expected_loss_gate(1, 5, 1, eligible=False)
    assert expected_loss_gate(
        0.7, 5, 1, eligible=True, reviewer_error=0.5, reviewer_wrong_cost=1
    )
    with pytest.raises(ValueError):
        expected_loss_gate(float("nan"), 5, 1, eligible=True)


def test_conformal_penalty_requires_real_support():
    from backend.safety import Observation, conformal_risk

    good, bad = Observation(0.9, 0), Observation(0.3, 1)
    result = conformal_risk([good, bad] * 5, [0.2, 0.5, 0.95], 0.15)
    assert result.threshold == 0.5
    assert result.risk == pytest.approx(1 / 11)
    assert conformal_risk([good], [0.5], 0.1).threshold is None
    assert conformal_risk([], [0.5], 0.1).threshold is None


def test_recent_errors_affect_weighted_calibration_and_low_ess_abstains():
    from backend.safety import TimedObservation, drift_calibration

    rows = [TimedObservation(0.9, 0, 0)] * 10 + [TimedObservation(0.9, 1, 100)]
    assert drift_calibration(rows, [0.5], 0.2, now=100, half_life=1000).threshold == 0.5
    result = drift_calibration(rows, [0.5], 0.2, now=100, half_life=1)
    assert result.threshold is None
    assert result.effective_n == pytest.approx(1)
    with pytest.raises(ValueError):
        drift_calibration(rows, [0.5], 0.2, now=99, half_life=1)


@pytest.mark.parametrize(
    ("version", "env", "usage", "trace", "expected"),
    [
        ("v2", "cloud", "used", True, "affected"),
        ("v2", "cloud", "used", False, "verify"),
        (None, "cloud", "used", True, "verify"),
        ("v1", None, None, False, "excluded"),
        (None, "cloud", "viewed", False, "excluded"),
    ],
)
def test_audit_evidence(version, env, usage, trace, expected):
    from backend.safety import audit_exposure

    result = audit_exposure(
        target_tenant="a",
        target_revision="r1",
        target_version="v2",
        target_environment="cloud",
        tenant="a",
        revision="r1",
        version=version,
        environment=env,
        usage=usage,
        has_trace=trace,
    )
    assert result.classification == expected


def test_audit_quarantines_unknown_identity():
    from backend.safety import audit_exposure

    args = dict(
        target_tenant="a",
        target_revision="r1",
        target_version="v2",
        target_environment="cloud",
        revision=None,
        version="v2",
        environment="cloud",
        usage=None,
        has_trace=False,
    )
    assert audit_exposure(**args, tenant=None).classification == "quarantine"
    assert audit_exposure(**args, tenant="b").classification == "excluded"


def test_black_box_rejection_checks_provenance_and_exact_text():
    from backend.safety import CheckedSource, reject_answer

    source = CheckedSource("r1", "Approved steps")
    args = dict(sources=[source], p_correct=0.9, wrong_cost=5, review_cost=1)
    assert reject_answer(
        {"revision_id": "r1", "answer": "Approved steps"}, **args
    ).accepted
    assert not reject_answer(
        {"revision_id": "r1", "answer": "Unsupported addition"}, **args
    ).accepted
    assert not reject_answer(
        {"revision_id": "r2", "answer": "Approved steps"}, **args
    ).accepted
    assert not reject_answer(
        {"revision_id": "r1", "answer": "Approved steps", "p_correct": 1}, **args
    ).accepted
    assert not reject_answer(
        {"revision_id": "r1", "answer": "Approved steps"},
        **{**args, "sources": [source, CheckedSource("r2", "Conflicting steps")]},
    ).accepted
