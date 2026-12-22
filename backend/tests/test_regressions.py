"""Additional RC regression assertions using only SQLite and deterministic Meko."""

import pytest
from fastapi import HTTPException


from backend.contracts import DecisionRequest, ReplyCreate, RevisionCreate, Tenant
from backend.meko import FakeMeko
from backend.safety import TimedObservation, drift_calibration, expected_loss_gate
from backend.storage import Storage
from backend.workflow import Workflow


@pytest.fixture
def local(tmp_path):
    storage = Storage(tmp_path / "audit.sqlite")
    meko = FakeMeko()
    tenant = Tenant(tenant_id="qa", datapack_id=meko.create_datapack("qa"))
    with storage.transaction(write=True) as db:
        db.execute(
            "INSERT INTO tenants VALUES (?, ?)", (tenant.tenant_id, tenant.datapack_id)
        )
        db.execute(
            "INSERT INTO tickets VALUES (?, ?, ?, ?, ?)",
            ("qa", "t", "export hangs", "v2", "cloud"),
        )
    return Workflow(storage, meko), tenant


def publish(local, fix_id, request_id, answer, parent=None, *, activate=True):
    workflow, tenant = local
    revision = workflow.publish(
        tenant.tenant_id,
        RevisionCreate(
            fix_id=fix_id,
            request_id=request_id,
            answer=answer,
            approved_by="qa-reviewer",
            environment="cloud",
            version="v2",
            evidence_refs=["qa-evidence"],
            parent_revision_id=parent,
        ),
    )
    if activate:
        revision = workflow.sync(tenant, revision.revision_id)
        assert revision.status == "active"
    return revision


def decide(local, revision):
    workflow, tenant = local
    return workflow.decide(
        tenant,
        "t",
        DecisionRequest(
            fix_id=revision.fix_id,
            candidate={"answer": revision.answer, "revision_id": revision.revision_id},
            p_correct=1,
            wrong_cost=5,
            review_cost=1,
        ),
    )


def confirmed_reply(trace, reply_id):
    assert trace.accepted
    return ReplyCreate(
        reply_id=reply_id,
        usage="used",
        trace_id=trace.trace_id,
        revision_id=trace.revision_id,
        version=trace.version,
        environment=trace.environment,
        confirmed_answer=trace.answer,
    )


def test_drift_does_not_drop_loss_when_finite_timestamp_difference_overflows():
    # The endpoints are two half-lives apart, so the older loss has weight 1/4.
    # Penalized risk is (1 + 1/4)/(1 + 1 + 1 + 1/4), above 0.36.
    rows = [
        TimedObservation(0.9, 1, -1e308),
        TimedObservation(0.9, 0, 1e308),
        TimedObservation(0.9, 0, 1e308),
    ]
    result = drift_calibration(rows, [0.8], 0.36, now=1e308, half_life=1e308)
    assert not result.accepts(0.9), result


def test_unrepresentable_cost_is_a_validation_error_for_python_callers():
    with pytest.raises(ValueError):
        expected_loss_gate(0.9, 10**400, 1, eligible=True)


def test_confirm_should_not_reuse_a_draft_when_current_decision_reports_conflict(local):
    workflow, tenant = local
    first = publish(local, "export", "initial", "Split exports by month.")
    draft = decide(local, first)
    publish(local, "alternate", "second", "Do not split; use background export.")
    assert decide(local, first).reason == "conflicting_sources"
    with pytest.raises(HTTPException) as exc:
        workflow.record_reply(
            tenant.tenant_id, "t", confirmed_reply(draft, "new-reply")
        )
    assert exc.value.status_code == 409


def test_confirmed_exposure_upgrades_earlier_incomplete_case(local):
    workflow, tenant = local
    old = publish(local, "export", "initial", "Split exports by month.")
    workflow.record_reply(
        tenant.tenant_id,
        "t",
        ReplyCreate(reply_id="a-missing", version="v2", environment="cloud"),
    )
    draft = decide(local, old)
    workflow.record_reply(tenant.tenant_id, "t", confirmed_reply(draft, "b-confirmed"))
    publish(
        local,
        "export",
        "correction",
        "Use background export.",
        old.revision_id,
        activate=False,
    )
    (case,) = workflow.review_queue(tenant.tenant_id)
    assert (case["classification"], case["reply_id"], case["trace_id"]) == (
        "affected",
        "b-confirmed",
        draft.trace_id,
    )


def test_historical_retry_after_withdrawal_does_not_authorize_new_reply(local):
    workflow, tenant = local
    old = publish(local, "export", "initial", "Split exports by month.")
    receipt = confirmed_reply(decide(local, old), "existing-reply")
    original = workflow.record_reply(tenant.tenant_id, "t", receipt)
    publish(
        local,
        "export",
        "correction",
        "Use background export.",
        old.revision_id,
        activate=False,
    )
    assert workflow.record_reply(tenant.tenant_id, "t", receipt) == original
    with pytest.raises(HTTPException) as exc:
        workflow.record_reply(
            tenant.tenant_id,
            "t",
            receipt.model_copy(update={"reply_id": "another-reply"}),
        )
    assert exc.value.status_code == 409


def test_outage_blocks_fresh_receipts_but_does_not_erase_saved_receipts(
    local, monkeypatch
):
    from backend.meko import MekoError

    workflow, tenant = local
    old = publish(local, "export", "first", "Approved text")
    draft = decide(local, old)
    receipt = confirmed_reply(draft, "saved")
    result = workflow.record_reply(tenant.tenant_id, "t", receipt)

    def offline(*args, **kwargs):
        raise MekoError("offline")

    monkeypatch.setattr(workflow.meko, "search", offline)
    assert workflow.record_reply(tenant.tenant_id, "t", receipt) == result
    with pytest.raises(HTTPException) as exc:
        workflow.record_reply(tenant.tenant_id, "t", confirmed_reply(draft, "new"))
    assert exc.value.status_code == 409
