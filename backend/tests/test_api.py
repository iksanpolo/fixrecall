import asyncio
import importlib
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest


class TestClient:
    __test__ = False

    def __init__(self, app):
        self.app = app

    def _request(self, method, path, **kwargs):
        async def send():
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=self.app),
                base_url="http://testserver",
            ) as client:
                return await client.request(method, path, **kwargs)

        return asyncio.run(send())

    def get(self, path, **kwargs):
        return self._request("GET", path, **kwargs)

    def post(self, path, **kwargs):
        return self._request("POST", path, **kwargs)


@pytest.fixture
def client(tmp_path):
    create_app = importlib.import_module("backend.app").create_app
    return TestClient(
        create_app(
            tmp_path / "test.sqlite",
            admin_token="admin-test",
            tenant_tokens={"a": "tenant-a-test", "b": "tenant-b-test"},
        )
    )


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def provision(client, tenant="a"):
    response = client.post(
        "/tenants", headers=auth("admin-test"), json={"tenant_id": tenant}
    )
    assert response.status_code == 201, response.text
    return response.json()["datapack_id"]


def test_tenant_isolation(client):
    assert provision(client) != provision(client, "b")
    a, b = auth("tenant-a-test"), auth("tenant-b-test")
    ticket = {"ticket_id": "t1", "symptoms": "private org A", "version": "v2"}
    assert client.post("/tenants/a/tickets", headers=a, json=ticket).status_code == 201
    assert client.get("/tenants/a/tickets/t1", headers=b).status_code == 404
    assert client.get("/tenants/b/tickets/t1", headers=b).status_code == 404
    assert (
        client.get("/tenants/a/tickets/t1", headers=a).json()["symptoms"]
        == "private org A"
    )
    assert (
        client.post(
            "/tenants/b/tickets", headers=b, json={**ticket, "symptoms": "B"}
        ).status_code
        == 201
    )
    assert client.get("/tenants/b/tickets/t1", headers=b).json()["symptoms"] == "B"


def test_unknown_fields(client):
    provision(client)
    response = client.post(
        "/tenants/a/tickets",
        headers=auth("tenant-a-test"),
        json={"ticket_id": "t1", "symptoms": "export", "tenant_id": "b"},
    )
    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == "extra_forbidden"


auth_a = auth("tenant-a-test")
base = "/tenants/a"


def revision(client, request_id, answer, *, parent=None, environment="cloud"):
    body = dict(
        request_id=request_id,
        fix_id="export",
        version="v2",
        environment=environment,
        answer=answer,
        approved_by="reviewer",
        evidence_refs=["test-evidence"],
        parent_revision_id=parent,
    )
    response = client.post(base + "/revisions", headers=auth_a, json=body)
    assert response.status_code == 202, response.text
    return response.json()


def sync(client, rev):
    response = client.post(f"{base}/revisions/{rev}/sync", headers=auth_a)
    assert response.status_code == 200, response.text
    return response.json()


def ticket(client, tid, environment="cloud"):
    assert (
        client.post(
            base + "/tickets",
            headers=auth_a,
            json=dict(
                ticket_id=tid,
                symptoms="export timeout",
                version="v2",
                environment=environment,
            ),
        ).status_code
        == 201
    )


def decide(client, tid, rev, answer, **kwargs):
    response = client.post(
        f"{base}/tickets/{tid}/decisions",
        headers=auth_a,
        json={
            "fix_id": "export",
            "candidate": {"revision_id": rev, "answer": answer},
            "p_correct": 0.99,
            "wrong_cost": 5,
            "review_cost": 1,
            **kwargs,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def reply(client, tid, rid, **kwargs):
    return client.post(
        f"{base}/tickets/{tid}/replies",
        headers=auth_a,
        json=dict(
            reply_id=rid,
            version="v2",
            environment="cloud",
            confirmed_answer="split by month"
            if kwargs.get("usage") == "used"
            else None,
            **kwargs,
        ),
    )


def test_revision_correction_blocks_stale_use_and_preserves_other_scope(client):
    provision(client)
    for tid, env in [
        ("known", "cloud"),
        ("unknown", "cloud"),
        ("later", "cloud"),
        ("control", "onprem"),
    ]:
        ticket(client, tid, env)
    r1 = revision(client, "req1", "split by month")["revision_id"]
    control = revision(client, "req-control", "split by month", environment="onprem")[
        "revision_id"
    ]
    assert sync(client, r1)["status"] == "active"
    assert sync(client, control)["status"] == "active"
    used = decide(client, "known", r1, "split by month")
    assert used["accepted"]
    stale_draft = decide(client, "later", r1, "split by month")
    assert (
        reply(
            client,
            "known",
            "rep1",
            usage="used",
            trace_id=used["trace_id"],
            revision_id=r1,
        ).status_code
        == 201
    )
    assert reply(client, "unknown", "rep2").status_code == 201
    assert reply(client, "later", "rep3", usage="not_used").status_code == 201
    r2 = revision(client, "req2", "background export", parent=r1)
    assert r2["status"] == "pending"
    assert (
        revision(client, "req2", "background export", parent=r1)["revision_id"]
        == r2["revision_id"]
    )
    assert (
        reply(
            client,
            "later",
            "rep4",
            usage="used",
            trace_id=stale_draft["trace_id"],
            revision_id=r1,
        ).status_code
        == 409
    )
    assert not decide(client, "later", r1, "split by month")["accepted"]
    assert sync(client, r2["revision_id"])["status"] == "active"
    assert decide(client, "later", r2["revision_id"], "background export")["accepted"]
    assert decide(client, "control", control, "split by month")["accepted"]
    queue = client.get(base + "/review-queue", headers=auth_a).json()
    assert {r["ticket_id"]: r["classification"] for r in queue} == {
        "known": "affected",
        "unknown": "verify",
    }
    assert next(r for r in queue if r["ticket_id"] == "unknown")["trace_id"] is None
    assert (
        client.get(base + "/traces/" + used["trace_id"], headers=auth_a).json() == used
    )


def test_missing_traces_fail_closed_and_black_box_rejects_unsupported_output(client):
    provision(client)
    ticket(client, "t1")
    r1 = revision(client, "req1", "only approved steps")["revision_id"]
    sync(client, r1)
    assert (
        client.get(base + "/traces/does-not-exist", headers=auth_a).status_code == 404
    )
    assert (
        reply(client, "t1", "missing", usage="used", revision_id=r1).status_code == 409
    )
    rejected = decide(client, "t1", r1, "only approved steps plus unsupported steps")
    assert not rejected["accepted"] and rejected["answer"] is None
    assert not decide(client, "t1", r1, "only approved steps", p_correct=None)[
        "accepted"
    ]
    assert (
        reply(
            client,
            "t1",
            "reject",
            usage="used",
            revision_id=r1,
            trace_id=rejected["trace_id"],
        ).status_code
        == 409
    )


def test_foreign_revision_and_trace_not_usable_or_visible(client):
    provision(client)
    provision(client, "b")
    ticket(client, "t1")
    r1 = revision(client, "req1", "only tenant A knows")["revision_id"]
    sync(client, r1)
    trace = decide(client, "t1", r1, "only tenant A knows")["trace_id"]
    b = auth("tenant-b-test")
    assert (
        client.post(
            "/tenants/b/tickets",
            headers=b,
            json=dict(
                ticket_id="t1",
                symptoms="export timeout",
                version="v2",
                environment="cloud",
            ),
        ).status_code
        == 201
    )
    for url in ("/traces/" + trace, "/revisions/" + r1):
        response = client.get("/tenants/b" + url, headers=b)
        assert (
            response.status_code == 404 and "only tenant A knows" not in response.text
        )
    response = client.post(
        "/tenants/b/tickets/t1/decisions",
        headers=b,
        json=dict(
            fix_id="export",
            candidate={"revision_id": r1, "answer": "guess"},
            p_correct=1,
            wrong_cost=1,
            review_cost=1,
        ),
    )
    assert response.status_code == 201 and not response.json()["accepted"]
    assert response.json()["source_ids"] == []
    assert client.get("/tenants/b/review-queue", headers=b).json() == []
    response = client.post(
        "/tenants/b/tickets/t1/replies",
        headers=b,
        json=dict(
            reply_id="foreign",
            revision_id=r1,
            trace_id=trace,
            usage="used",
            environment="cloud",
            version="v2",
        ),
    )
    assert response.status_code == 404


def test_benchmark_run_storage_is_tenant_scoped(client):
    provision(client)
    provision(client, "b")
    payload = dict(
        run_id="run1",
        strategy="structured-database",
        model="fixed-model",
        dataset="held-out-v1",
        sample_count=3,
        failure_count=1,
    )
    res = client.post(base + "/benchmark-runs", headers=auth_a, json=payload)
    assert res.status_code == 201, res.text
    path = "/benchmark-runs/run1"
    assert client.get(base + path, headers=auth_a).json() == res.json()
    assert (
        client.get("/tenants/b" + path, headers=auth("tenant-b-test")).status_code
        == 404
    )
    assert (
        client.post(
            base + "/benchmark-runs",
            headers=auth_a,
            json={**payload, "run_id": "bad", "failure_count": 4},
        ).status_code
        == 422
    )


def test_discovery_only_returns_scoped_approved_candidates(client):
    provision(client)
    provision(client, "b")
    ticket(client, "t1")
    r1 = revision(client, "req1", "only tenant A knows")["revision_id"]
    path = "/tickets/t1/candidates"
    assert client.get(base + path, headers=auth_a).json() == {
        "status": "empty",
        "sources": [],
    }
    sync(client, r1)
    result = client.get(base + path, headers=auth_a).json()
    assert result["status"] == "ok" and result["sources"][0]["revision_id"] == r1
    assert result["sources"][0]["answer"] == "only tenant A knows"
    b = auth("tenant-b-test")
    assert (
        client.post(
            "/tenants/b/tickets",
            headers=b,
            json=dict(
                ticket_id="t1",
                symptoms="export timeout",
                version="v2",
                environment="cloud",
            ),
        ).status_code
        == 201
    )
    assert client.get("/tenants/b" + path, headers=b).json() == {
        "status": "empty",
        "sources": [],
    }


def test_sync_waits_and_never_replays_uncertain_mutations(tmp_path):
    from backend.app import create_app
    from backend.meko import FakeMeko, MekoError

    class DelayedFake(FakeMeko):
        checks = 0
        writes = []
        break_add = False

        def visible(self, *args):
            self.checks += 1
            return self.checks > 1 and super().visible(*args)

        def add(self, *args):
            self.writes.append("add")
            if self.break_add:
                raise MekoError("uncertain add")
            return super().add(*args)

        def revoke(self, *args):
            self.writes.append("revoke")
            return super().revoke(*args)

    meko = DelayedFake()
    client = TestClient(
        create_app(
            tmp_path / "sync.sqlite",
            meko=meko,
            admin_token="admin-test",
            tenant_tokens={"a": "tenant-a-test"},
        )
    )
    provision(client)
    ticket(client, "t1")
    r1 = revision(client, "req1", "old")["revision_id"]
    pending = sync(client, r1)
    assert pending["status"] == "pending" and pending["sync_status"] == "waiting"
    assert sync(client, r1)["status"] == "active" and meko.writes == ["add"]
    r2 = revision(client, "req2", "new", parent=r1)["revision_id"]
    meko.break_add = True
    for _ in range(2):
        state = sync(client, r2)
        assert (
            state["status"] == "pending"
            and state["sync_status"] == "blocked"
            and state["sync_step"] == "add"
        )
    assert meko.writes == ["add", "revoke", "add"]
    assert not decide(client, "t1", r1, "old")["accepted"]


def test_approval_is_immutable_and_request_key_cannot_change_payload(client):
    provision(client)
    r1 = revision(client, "req1", "old")["revision_id"]
    sync(client, r1)
    payload = dict(
        request_id="req1",
        fix_id="export",
        version="v2",
        environment="cloud",
        answer="tampered",
        approved_by="reviewer",
        evidence_refs=["test-evidence"],
    )
    assert (
        client.post(base + "/revisions", headers=auth_a, json=payload).status_code
        == 409
    )
    assert (
        client.post(
            base + "/revisions", headers=auth_a, json={**payload, "request_id": "req2"}
        ).status_code
        == 409
    )
    assert (
        client.get(f"{base}/revisions/{r1}", headers=auth_a).json()["answer"] == "old"
    )


def test_uncertain_datapack_creation_cannot_create_a_second_pack(tmp_path):
    from backend.app import create_app
    from backend.meko import FakeMeko, MekoError

    class LostResponse(FakeMeko):
        attempts = 0

        def create_datapack(self, tenant_id):
            self.attempts += 1
            super().create_datapack(tenant_id)
            raise MekoError("Lost successful response")

    adapter = LostResponse()
    for _ in range(2):
        client = TestClient(
            create_app(
                tmp_path / "retry.sqlite",
                meko=adapter,
                admin_token="admin-test",
                tenant_tokens={"a": "tenant-a-test"},
            )
        )
        assert (
            client.post(
                "/tenants", headers=auth("admin-test"), json={"tenant_id": "a"}
            ).status_code
            == 503
        )
        assert client.get(base, headers=auth_a).status_code == 404
    assert adapter.attempts == 1


def test_forbidden_reply_edits_require_reconfirmation(client):
    provision(client)
    ticket(client, "t1")
    r1 = revision(client, "req1", "exact text")["revision_id"]
    sync(client, r1)
    accepted = decide(client, "t1", r1, "exact text")
    assert accepted["accepted"]
    response = client.post(
        base + "/tickets/t1/replies",
        headers=auth_a,
        json=dict(
            reply_id="edit",
            version="v2",
            environment="cloud",
            usage="used",
            revision_id=r1,
            trace_id=accepted["trace_id"],
            confirmed_answer="exact text ",
        ),
    )
    assert response.status_code == 409


def test_concurrent_corrections_cannot_fork_the_active_revision(client):
    provision(client)
    r1 = revision(client, "req1", "old")["revision_id"]
    sync(client, r1)

    def attempt(i):
        return client.post(
            base + "/revisions",
            headers=auth_a,
            json=dict(
                request_id=f"competing-{i}",
                fix_id="export",
                version="v2",
                environment="cloud",
                answer=f"new-{i}",
                approved_by="reviewer",
                evidence_refs=["test-evidence"],
                parent_revision_id=r1,
            ),
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(attempt, [1, 2]))
    assert sorted(r.status_code for r in responses) == [202, 409]
    winner = next(r.json() for r in responses if r.status_code == 202)
    assert sync(client, winner["revision_id"])["status"] == "active"


def test_search_outage_and_missing_context_are_not_empty_success(tmp_path):
    from backend.app import create_app
    from backend.meko import FakeMeko, MekoError

    class Outage(FakeMeko):
        def search(self, *args):
            raise MekoError("do not disclose provider internals")

    client = TestClient(
        create_app(
            tmp_path / "outage.sqlite",
            meko=Outage(),
            admin_token="admin-test",
            tenant_tokens={"a": "tenant-a-test"},
        )
    )
    provision(client)
    ticket(client, "complete")
    ticket(client, "incomplete", None)
    for tid, status, reason in [
        ("complete", "unavailable", "retrieval_unavailable"),
        ("incomplete", "missing_scope", "missing_scope"),
    ]:
        found = client.get(f"{base}/tickets/{tid}/candidates", headers=auth_a).json()
        assert found == {"status": status, "sources": []}
        decision = decide(client, tid, "claimed", "unverified")
        assert decision["reason"] == reason and not decision["accepted"]
