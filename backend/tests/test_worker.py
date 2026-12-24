import asyncio
from threading import Event

from backend.app import create_app
from backend.contracts import Tenant
from backend.meko import FakeMeko, MekoError
from backend.tests.test_api import TestClient, provision, revision, sync
from backend.worker import run_due


class Flaky(FakeMeko):
    available = True
    lost_response = False
    writes = 0
    checks = 0

    def probe(self):
        self.checks += 1
        return self.available

    def add(self, *args):
        self.writes += 1
        result = super().add(*args)
        if self.lost_response:
            raise MekoError("Lost response")
        return result


def setup(tmp_path):
    adapter = Flaky()
    app = create_app(
        tmp_path / "worker.sqlite",
        meko=adapter,
        admin_token="admin-test",
        tenant_tokens={"a": "tenant-a-test"},
    )
    client = TestClient(app)
    tenant = Tenant(tenant_id="a", datapack_id=provision(client))
    rid = revision(client, "req1", "old")["revision_id"]
    return client, adapter, tenant, rid


def age(workflow):
    with workflow.storage.transaction(write=True) as db:
        db.execute("UPDATE outbox SET updated_at='2000-01-01T00:00:00+00:00'")


def test_retry_preflight_capped_and_recovery(tmp_path):
    client, adapter, tenant, rid = setup(tmp_path)
    workflow = client.app.state.workflow
    adapter.available = False
    stop = Event()
    for delay in (2, 4, 8, 16, 32, 60, 60):
        age(workflow)
        run_due(workflow, stop)
        assert workflow.get_revision("a", rid).sync_status == "waiting"
        with workflow.storage.transaction() as db:
            assert (
                db.execute("SELECT delay_seconds FROM sync_backoff").fetchone()[0]
                == delay
            )
        checks = adapter.checks
        run_due(workflow, stop)
        workflow.sync(tenant, rid, expected_update="stale")
        assert checks == adapter.checks
    assert adapter.writes == 0
    adapter.available = True
    age(workflow)
    run_due(workflow, stop)
    assert workflow.get_revision("a", rid).status == "active"
    assert adapter.writes == 1
    with workflow.storage.transaction() as db:
        assert db.execute("SELECT * FROM sync_backoff").fetchone() is None


def test_worker_never_replays_lost_write_or_claim(tmp_path):
    client, adapter, _, rid = setup(tmp_path)
    workflow = client.app.state.workflow
    adapter.lost_response = True
    for _ in range(3):
        age(workflow)
        run_due(workflow, Event())
    assert sync(client, rid)["sync_status"] == "blocked"
    assert adapter.writes == 1
    with workflow.storage.transaction(write=True) as db:
        db.execute("UPDATE outbox SET state='running'")
    age(workflow)
    run_due(workflow, Event())
    assert workflow.get_revision("a", rid).sync_status == "running"
    assert adapter.writes == 1


def test_worker_lifespan_correction_and_delayed_visibility(tmp_path, monkeypatch):
    client, adapter, _, rid = setup(tmp_path)
    assert sync(client, rid)["status"] == "active"
    correction = revision(client, "req2", "new", parent=rid)["revision_id"]
    app = client.app
    workflow = app.state.workflow
    age(workflow)
    monkeypatch.setenv("FIXRECALL_WORKER", "1")

    async def run(status):
        async with app.router.lifespan_context(app):
            for _ in range(100):
                if workflow.get_revision("a", correction).sync_status == status:
                    return
                await asyncio.sleep(0.02)
            raise AssertionError("Worker failed to process due correction")

    with monkeypatch.context() as patch:
        patch.setattr(adapter, "visible", lambda *args: False)
        asyncio.run(run("waiting"))
    assert workflow.get_revision("a", rid).status == "withdrawn"
    age(workflow)
    asyncio.run(run("done"))
    assert workflow.get_revision("a", correction).status == "active"
    assert adapter.writes == 2


def test_worker_and_manual_sync_share_claim(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor

    client, adapter, _, rid = setup(tmp_path)
    workflow = client.app.state.workflow
    age(workflow)
    started, release = Event(), Event()
    write = adapter.add

    def slow_add(*args):
        started.set()
        assert release.wait(5)
        return write(*args)

    monkeypatch.setattr(adapter, "add", slow_add)
    with ThreadPoolExecutor(max_workers=1) as pool:
        job = pool.submit(run_due, workflow, Event())
        try:
            assert started.wait(5)
            assert sync(client, rid)["sync_status"] == "running"
        finally:
            release.set()
        job.result()
    assert workflow.get_revision("a", rid).status == "active"
    assert adapter.writes == 1
